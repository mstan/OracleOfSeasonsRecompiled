/* Oracle overworld instances, using the original compiled room loader and AI.
 * Each neighbor owns terrain, actors and graphics. The live machine alone owns
 * Link, inventory, progress, audio, saves and the execution stack.
 * Addresses are generated from the byte-verified Stewmath disassembly. */
#include "oracle_world.h"
#include "oracle_mods.h"
#include "gbrt.h"
#include "ppu.h"
#include "gb_snapshot.h"
#include "gb_custom_view.h"
#include "gb_debug_json.h"
#include "debug_server.h"
#include "reference/oracle_symbols.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CACHE 48
typedef struct {
    uint8_t valid, room, group, modifier;
    uint32_t age, ticks;
    uint8_t ram[0x8000], vram[0x4000], oam[160], bg[64], obj[64], lcdc, camera_x, camera_y;
} Room;
typedef struct {
    uint32_t version, frame, handoffs, failures, ticks;
    int group, modifier, room, live;
    Room rooms[CACHE];
} World;
static World w;
static GBContext *main_ctx, *scratch;
static int simulating, enabled=1, native_view;
static uint32_t progress_hash;
static uint8_t priority[GB_CUSTOM_FRAME_SIZE], opaque[GB_CUSTOM_FRAME_SIZE];
static int local_scene(const Room *r);
static unsigned saved(const Room *r,unsigned a);
static unsigned get(const GBContext *c,unsigned a){return c->wram[a-0xc000];}
static void put(GBContext *c,unsigned a,unsigned v){c->wram[a-0xc000]=(uint8_t)v;}
static int clamp(int n,int lo,int hi){return n<lo?lo:n>hi?hi:n;}
static int world_width(unsigned group){return group>=2?16:OS_AGES?OS_OVERWORLD_WIDTH:group==1?11:OS_OVERWORLD_WIDTH;}
static int world_height(unsigned group){return group>=2?16:OS_AGES?OS_OVERWORLD_HEIGHT:group==1?8:OS_OVERWORLD_HEIGHT;}
static void camera(GBContext *c,int width,int *x,int *y){
    int room=get(c,OS_wActiveRoom),group=get(c,OS_wActiveGroup),extent=world_width(group)*160;
    *x=(room&15)*160+(int)get(c,OS_w1Link_xh)-width/2;
    *y=(room>>4)*128+(int)get(c,OS_w1Link_yh)-64;
    *x=width>=extent?(extent-width)/2:clamp(*x,0,extent-width);
    *y=clamp(*y,0,world_height(group)*128-128);
}
static int supported(GBContext *c){
    return get(c,OS_wThreadStateBuffer+14)==2 && get(c,OS_wActiveGroup)<4 &&
        !get(c,OS_wRoomIsLarge) &&
        get(c,OS_wRoomWidth)==20 && get(c,OS_wRoomHeight)==16;
}
static int ordinary(GBContext *c){
    return supported(c) && get(c,OS_wThreadStateBuffer+15)==1 &&
        !get(c,OS_wOpenedMenuType) && !get(c,OS_wTextIsActive) &&
        !get(c,OS_wWarpTransition2) && !get(c,OS_wDisabledObjects) &&
        get(c,OS_wScrollMode)==1 && get(c,OS_wScreenTransitionState)==2;
}
static int room_ready(GBContext *c){
    return get(c,OS_wThreadStateBuffer+14)==2 && get(c,OS_wThreadStateBuffer+15)==1 &&
        !get(c,OS_wOpenedMenuType) && !get(c,OS_wWarpTransition2) &&
        (get(c,OS_wScrollMode)&0x7f)==1 && get(c,OS_wScreenTransitionState)==2 &&
        (get(c,OS_wRoomWidth)==20 || get(c,OS_wRoomWidth)==30) &&
        (get(c,OS_wRoomHeight)==16 || get(c,OS_wRoomHeight)==22);
}
static int room_opening(GBContext *c){
    return get(c,OS_wThreadStateBuffer+14)==2 && !get(c,OS_wOpenedMenuType) &&
        get(c,OS_wScrollMode)==2 && get(c,OS_wScreenTransitionState)<=1;
}
static Room *find(unsigned group,unsigned room){
    for(unsigned i=0;i<CACHE;i++)if(w.rooms[i].valid==1 && w.rooms[i].group==group && w.rooms[i].room==room)return &w.rooms[i];
    return NULL;
}
static Room *slot(unsigned group,unsigned room){
    Room *r=find(group,room); if(r)return r;
    for(unsigned i=0;i<CACHE;i++)if(w.rooms[i].valid==2 && w.rooms[i].group==group && w.rooms[i].room==room)return &w.rooms[i];
    unsigned oldest=0;
    for(unsigned i=0;i<CACHE;i++){
        if(!w.rooms[i].valid){oldest=i;break;}
        if(w.rooms[i].age<w.rooms[oldest].age)oldest=i;
    }
    r=&w.rooms[oldest];memset(r,0,sizeof *r);r->group=group;r->room=room;return r;
}
static void capture(Room *r,GBContext *c){
    GBPPU *p=c->ppu;
    memcpy(r->ram,c->wram,sizeof r->ram);memcpy(r->vram,c->vram,sizeof r->vram);
    /* Observe the list produced by this tick, not the prior frame's hardware
     * DMA. A scratch scope starts at the live machine's VBlank boundary. */
    memcpy(r->oam,c->wram+0xb00,sizeof r->oam);memcpy(r->bg,p->bg_palette_ram,64);memcpy(r->obj,p->obj_palette_ram,64);
    r->lcdc=p->lcdc;r->camera_x=c->hram[OS_hCameraX-0xff80];r->camera_y=c->hram[OS_hCameraY-0xff80];
    r->valid=1;r->modifier=get(c,OS_wRoomStateModifier);r->age=w.frame;
}
static void local(GBContext *c,const Room *r,int adopting){
    /* bank6.loadLinkAndCompanionAnimationFrame_body DMAs changing player
     * frames to 1:8700 and companion frames to 1:8600. Their var32 frame cache
     * travels with the player, so the corresponding graphics must travel too. */
    uint8_t player_gfx[0x200];memcpy(player_gfx,c->vram+0x2600,sizeof player_gfx);
    /* Source wram.s: room identity/tileset fields, screen variables, collision
     * and layout pages, object bank, graphics buffers and tileset mappings.
     * The CPU stack (C100-C2DF), sound driver and C600-C9FF save data stay live. */
    unsigned lo=OS_wActiveGroup-0xc000,hi=OS_wWarpDestGroup-0xc000;
    memcpy(c->wram+lo,r->ram+lo,hi-lo);
    lo=OS_wLoadedObjectGfxIndex-0xc000;hi=OS_wLoadedTreeGfxActive-0xc000+1;
    memcpy(c->wram+lo,r->ram+lo,hi-lo);
    put(c,OS_wEnemyIDToLoadExtraGfx,r->ram[OS_wEnemyIDToLoadExtraGfx-0xc000]);
    put(c,OS_wInteractionIDToLoadExtraGfx,r->ram[OS_wInteractionIDToLoadExtraGfx-0xc000]);
    put(c,OS_wChangedTileQueueHead,r->ram[OS_wChangedTileQueueHead-0xc000]);
    put(c,OS_wChangedTileQueueTail,r->ram[OS_wChangedTileQueueTail-0xc000]);
    put(c,OS_wAnimationQueueHead,r->ram[OS_wAnimationQueueHead-0xc000]);
    put(c,OS_wAnimationQueueTail,r->ram[OS_wAnimationQueueTail-0xc000]);
    put(c,OS_wNumEnemies,r->ram[OS_wNumEnemies-0xc000]);
    memcpy(c->wram+0x300,r->ram+0x300,0x100); /* room script bytecode */
    memcpy(c->wram+0xd00,r->ram+0xd00,0x300);
    for(unsigned page=0;page<16;page++) {
        unsigned a=0x1000+page*0x100;
        /* Every type-zero object belongs to the player, including physical
         * projectiles in pages D6-DF. They travel across a seam together. */
        unsigned start=0x40;
        memcpy(c->wram+a+start,r->ram+a+start,0x100-start);
    }
    memcpy(c->wram+0x2000,r->ram+0x2000,0x2000);
    memcpy(c->wram+0x4000,r->ram+0x4000,0x240);
    memcpy(c->wram+0x4400,r->ram+0x4400,0x240);
    memcpy(c->vram,r->vram,sizeof r->vram);
    memcpy(c->vram+0x2600,player_gfx,sizeof player_gfx);
    memcpy(c->oam,r->oam,160);
    GBPPU *p=c->ppu;
    memcpy(p->bg_palette_ram,r->bg,64);memcpy(p->obj_palette_ram,r->obj,64);
    if(adopting){put(c,OS_wScrollMode,1);put(c,OS_wScreenTransitionState,2);put(c,OS_wScreenTransitionState+1,0);put(c,OS_wScreenTransitionState+2,0);}
}
static int provision(GBContext *c){
    if(scratch)return 1;
    scratch=gb_context_create_isolated(&c->config);
    if(!scratch)return 0;
    if(!gb_context_load_rom(scratch,c->rom,c->rom_size) ||
        (c->boot_rom_size && !gb_context_load_boot_rom(scratch,c->boot_rom,c->boot_rom_size))){
        gb_context_destroy(scratch);scratch=NULL;return 0;
    }
    memset(&scratch->callbacks,0,sizeof scratch->callbacks);
    scratch->trace_file=NULL;scratch->ppu_trace_file=NULL;
    return 1;
}
static void shadow(GBContext *c,unsigned room){
    int active=get(main_ctx,OS_wActiveRoom);
    int x=((active&15)-(int)(room&15))*160+(int)get(main_ctx,OS_w1Link_xh);
    int y=((active>>4)-(int)(room>>4))*128+(int)get(main_ctx,OS_w1Link_yh);
    put(c,OS_w1Link_xh,clamp(x,8,151));put(c,OS_w1Link_yh,clamp(y,8,119));
    /* AI reads Link's projected position, but this room never owns or draws
     * another Link. The native special-object handler must also stay off. */
    put(c,OS_w1Link_state,1);put(c,0xd000,0);put(c,OS_w1Link_visible,0);put(c,0xd024,0);
    put(c,OS_wDisabledObjects,1); /* Skip Link's update; retain enemy/interactions. */
    /* Player weapons are owned by the primary room. Do not replay them at
     * unchanged local coordinates in every neighboring simulation. They are
     * retained on the primary machine and carried by the seam handoff. */
    for(unsigned page=2;page<16;page++)put(c,0xd000+page*0x100,0);
    put(c,OS_wGameKeysPressed,0);put(c,OS_wGameKeysJustPressed,0);
    put(c,OS_wLinkHealth,get(main_ctx,OS_wLinkMaxHealth));
    c->io[0]=0xff;c->last_joypad=0xff;
}
static int initialize(Room *r){
    if(!provision(main_ctx) || !gb_context_copy_guest(scratch,main_ctx))return 0;
    put(scratch,OS_wWarpDestGroup,0x80|r->group);put(scratch,OS_wWarpDestRoom,r->room);
    put(scratch,OS_wWarpDestPos,0x55);put(scratch,OS_wWarpTransition,0x84);put(scratch,OS_wWarpTransition2,1);
    simulating=1;
    int ready=0;
    for(unsigned n=0;n<240;n++){
        gb_run_frame(scratch);
        if(get(scratch,OS_wActiveGroup)==r->group && get(scratch,OS_wActiveRoom)==r->room &&
            !get(scratch,OS_wWarpTransition2) && get(scratch,OS_wScreenTransitionState)==2 &&
            get(scratch,OS_wScrollMode)==1 && !get(scratch,OS_wPaletteThread_mode) &&
            get(scratch,OS_wThreadStateBuffer+15)==1){ready=1;break;}
        /* A speculative room must never wait on a prelude's player input. */
        if(get(scratch,OS_wTextIsActive)){
            ready=get(scratch,OS_wActiveGroup)==r->group && get(scratch,OS_wActiveRoom)==r->room && !get(scratch,OS_wWarpTransition2);
            break;
        }
    }
    if(ready){shadow(scratch,r->room);gb_run_frame(scratch);capture(r,scratch);}
    simulating=0;
    if(!ready){
        fprintf(stderr,"[Oracle world] deferred %u:%02x (guest %u:%02x, scroll=%u transition=%u warp=%u text=%u)\n",
            r->group,r->room,get(scratch,OS_wActiveGroup),get(scratch,OS_wActiveRoom),get(scratch,OS_wScrollMode),
            get(scratch,OS_wScreenTransitionState),get(scratch,OS_wWarpTransition2),get(scratch,OS_wTextIsActive));
        w.failures++;r->valid=2;r->age=w.frame;
    }
    return ready;
}
static void tick(Room *r){
    /* A cold state load can restore ready rooms before this process has ever
     * allocated its private guest. Host allocations are not serialized. */
    if(!provision(main_ctx) || !gb_context_copy_guest(scratch,main_ctx)) {w.failures++;return;}
    local(scratch,r,0);shadow(scratch,r->room);simulating=1;
    gb_run_frame(scratch);simulating=0;
    if(get(scratch,OS_wActiveGroup)!=r->group || get(scratch,OS_wActiveRoom)!=r->room)return;
    capture(r,scratch);r->ticks++;w.ticks++;
}
static int neighbor(unsigned room,unsigned dir){
    int x=room&15,y=room>>4;
    if(dir==0)y--;if(dir==1)x++;if(dir==2)y++;if(dir==3)x--;
    return x<0||x>=16||y<0||y>=16?-1:y*16+x;
}
static int indoor_small(const Room *r){
    return local_scene(r) && saved(r,OS_wRoomWidth)==20 && saved(r,OS_wRoomHeight)==16;
}
static int edge_index(unsigned dir,int i){return dir==0?i:dir==1?i*16+9:dir==2?112+i:i*16;}
static int edge_open(const Room *r,unsigned dir){
    int n=(dir&1)?8:10;
    for(int i=1;i<n-1;i++)if(!r->ram[OS_wRoomCollisions-0xc000+edge_index(dir,i)])return 1;
    return 0;
}
static int joined(const Room *a,const Room *b,unsigned dir){
    if(!a||!b||a->group!=b->group||!indoor_small(a)||!indoor_small(b))return 0;
    int n=(dir&1)?8:10;
    /* Only ordinary walkable edge cells connect rooms. Door/warp collision
     * masks (including 0x0a/0x05 door halves) are not geometric passages. */
    for(int i=1;i<n-1;i++)
        if(!a->ram[OS_wRoomCollisions-0xc000+edge_index(dir,i)] &&
           !b->ram[OS_wRoomCollisions-0xc000+edge_index(dir^2,i)])return 1;
    return 0;
}
static int component(const Room *active,uint8_t *members,int *bounds){
    memset(members,0,CACHE);members[active-w.rooms]=1;
    int count=1,changed=1;
    while(changed){changed=0;
        for(int i=0;i<CACHE;i++)if(members[i])for(unsigned d=0;d<4;d++){
            int nr=neighbor(w.rooms[i].room,d);if(nr<0)continue;
            Room *r=find(active->group,nr);
            if(r && !members[r-w.rooms] && joined(&w.rooms[i],r,d)){
                members[r-w.rooms]=1;count++;changed=1;
            }
        }
    }
    bounds[0]=bounds[1]=4096;bounds[2]=bounds[3]=0;
    for(int i=0;i<CACHE;i++)if(members[i]){
        int x=(w.rooms[i].room&15)*160,y=(w.rooms[i].room>>4)*128;
        if(x<bounds[0])bounds[0]=x;if(y<bounds[1])bounds[1]=y;
        if(x+160>bounds[2])bounds[2]=x+160;if(y+128>bounds[3])bounds[3]=y+128;
    }
    return count;
}
static void prepare_indoor(Room *active,int running){
    Room *queue[CACHE];uint8_t seen[CACHE]={0};int count=1;
    queue[0]=active;seen[active-w.rooms]=1;
    for(int i=0;i<count;i++)for(unsigned d=0;d<4;d++){
        Room *from=queue[i];int nr=neighbor(from->room,d);
        if(nr<0 || count>=CACHE || !edge_open(from,d))continue;
        Room *r=slot(from->group,nr);
        if(r->valid!=1 && !initialize(r))continue;
        if(!joined(from,r,d)||seen[r-w.rooms])continue;
        seen[r-w.rooms]=1;if(count<CACHE)queue[count++]=r;
    }
    if(running)for(int i=1;i<count;i++)if(queue[i]->age!=w.frame)tick(queue[i]);
}
static uint8_t released_keys(GBContext *c){(void)c;return 0xff;}
static int enter(GBContext *c,Room *dest,unsigned direction){
    /* Run the actual primary-machine transition without presenting its
     * scrolling frames. This commits room-entry music, script/global effects,
     * Gasha/seed-tree counters, visited flags and map state exactly once.
     * Speculative neighbors cannot commit any of those owner-side effects. */
    uint8_t player[16][0x40],player_gfx[0x200];
    memcpy(player_gfx,c->vram+0x2600,sizeof player_gfx);
    for(unsigned i=0;i<16;i++)memcpy(player[i],c->wram+0x1000+i*0x100,0x40);
    unsigned lx=get(c,OS_w1Link_xh),ly=get(c,OS_w1Link_yh);
    unsigned modifier=dest->modifier;
    GBPlatformCallbacks callbacks=c->callbacks;
    c->callbacks.get_joypad=released_keys;
    c->callbacks.on_vblank=NULL;c->callbacks.on_audio_sample=NULL;
    simulating=1;
    unsigned frames=0;
    for(;frames<180;frames++){
        gb_run_frame(c);
        if(get(c,OS_wActiveRoom)==dest->room && get(c,OS_wActiveGroup)==dest->group &&
            ordinary(c) && !get(c,OS_wPaletteThread_mode))break;
        /* An entry script owns its dialog/cutscene and resumes normally. */
        if(get(c,OS_wTextIsActive) || get(c,OS_wThreadStateBuffer+15)>5)break;
    }
    simulating=0;c->callbacks=callbacks;
    if(get(c,OS_wActiveRoom)!=dest->room || get(c,OS_wActiveGroup)!=dest->group ||
        !ordinary(c) || modifier!=get(c,OS_wRoomStateModifier))return 0;
    uint8_t music=get(c,OS_wActiveMusic),music2=get(c,OS_wActiveMusic2);
    local(c,dest,1);
    memcpy(c->vram+0x2600,player_gfx,sizeof player_gfx);
    put(c,OS_wActiveMusic,music);put(c,OS_wActiveMusic2,music2);
    for(unsigned i=0;i<16;i++)memcpy(c->wram+0x1000+i*0x100,player[i],0x40);
    unsigned nx=lx,ny=ly;
    if(direction==0)ny=127;if(direction==1)nx=0;if(direction==2)ny=0;if(direction==3)nx=159;
    for(unsigned i=1;i<16;i++){
        unsigned a=0xd000+i*0x100;
        if(get(c,a)){
            put(c,a+0x0d,get(c,a+0x0d)+nx-lx);
            put(c,a+0x0b,get(c,a+0x0b)+ny-ly);
        }
    }
    put(c,OS_w1Link_xh,nx);put(c,OS_w1Link_yh,ny);
    put(c,OS_wLinkLocalRespawnX,nx);put(c,OS_wLinkLocalRespawnY,ny);
    return 1;
}
static void reset(GBContext *c){
    if(c!=main_ctx)return;
    memset(&w,0,sizeof w);w.version=1;w.group=w.modifier=w.room=-1;
    progress_hash=0;
}
static size_t state_size(GBContext *c){return c==main_ctx?sizeof w:sizeof(uint32_t);}
static bool state_save(GBContext *c,void *data,size_t n){
    if(n!=state_size(c))return false;
    if(c==main_ctx)memcpy(data,&w,n);else memset(data,0,n);return true;
}
static bool state_valid(GBContext *c,const void *data,size_t n){
    if(n!=state_size(c))return false;
    if(c!=main_ctx)return true;
    const World *v=data;
    if(v->version!=1 || v->group< -1 || v->group>7 || v->room< -1 || v->room>255)return false;
    for(unsigned i=0;i<CACHE;i++)if(v->rooms[i].valid>2 || v->rooms[i].group>7)return false;
    return true;
}
static void state_restore(GBContext *c,const void *data,size_t n){if(c==main_ctx && n==sizeof w)memcpy(&w,data,n);}
static const GBSnapshotExtension extension={"oracle-world",1,state_size,state_save,state_valid,state_restore};

static int fade_offset,fade_bg,fade_obj;
static uint32_t color(const Room *r,unsigned index,int obj){
    const uint8_t *p=obj?r->obj:r->bg;
    int offset=0;
    if(((obj?fade_obj:fade_bg)>>(index/4))&1){
        /* Source wram.s: bank-two DE80/DEC0 are each room's unfaded
         * palettes. Do not fade an already-fading hardware snapshot twice. */
        p=r->ram+0x2e80+(obj?64:0);offset=fade_offset;
    }
    unsigned c=p[index*2]|(p[index*2+1]<<8);
    if(!offset)return 0xff000000u|((c&31)*255/31<<16)|(((c>>5)&31)*255/31<<8)|(((c>>10)&31)*255/31);
    unsigned red=clamp((int)(c&31)+offset,0,31),green=clamp((int)((c>>5)&31)+offset,0,31),blue=clamp((int)((c>>10)&31)+offset,0,31);
    return 0xff000000u|(red*255/31<<16)|(green*255/31<<8)|(blue*255/31);
}
static unsigned pixel(const Room *r,unsigned tile,unsigned attr,int x,int y,int obj){
    if(attr&0x20)x=7-x;if(attr&0x40)y=7-y;
    unsigned base=obj || (r->lcdc&0x10)?tile*16:0x1000+(int8_t)tile*16;
    base+=((attr&8)?0x2000:0)+y*2;
    return ((r->vram[base]>>(7-x))&1)|(((r->vram[base+1]>>(7-x))&1)<<1);
}
static const char *presentation="native";
static unsigned drawn_link;
static unsigned drawn_hud,interior_rooms,scene_width;
static int sprites_enabled=1,hud_enabled=1,view_camera_x,view_camera_y;
static unsigned saved(const Room *r,unsigned a){return r->ram[a-0xc000];}
static void hud(uint32_t *out,int width,const uint32_t *native){
    for(int y=0;y<16;y++){
        for(int x=0;x<width;x++)out[y*width+x]=native[y*160];
        memcpy(out+y*width+(width-160)/2,native+y*160,160*sizeof *out);
    }
}
static void panel(uint32_t *out,int width,const uint32_t *native,int top,int bottom){
    /* Move the native panel's side borders to the canvas edges. Extend its
     * eight-pixel background/border pattern; retain the original readable UI. */
    int center=(width-160)/2;
    for(int y=top;y<bottom;y++){
        /* Prefer a repeated background/border strip, never extend a unique
         * letter or item icon into the extra space beside the native UI. */
        int pattern=8,best=0;
        for(int a=8;a<152;a+=8){
            int count=0;
            for(int b=8;b<152;b+=8)
                if(!memcmp(native+y*160+a,native+y*160+b,8*sizeof *native))count++;
            if(count>best){best=count;pattern=a;}
        }
        for(int x=0;x<width;x++){
        int source;
        if(x<8)source=x;
        else if(x>=width-8)source=152+x-(width-8);
        else if(x>=center+8 && x<center+152)source=x-center;
        else source=pattern+(x&7);
        out[y*width+x]=native[y*160+source];
        }
    }
}
static void terrain(const Room *r,uint32_t *out,int width,int x,int y,int lx,int ly){
    unsigned metatile=r->ram[0xf00+(ly/16)*16+lx/16];
    unsigned sub=((ly&8)?2:0)+((lx&8)?1:0),map=0x3000+metatile*8;
    unsigned tile=r->ram[map+sub],attr=r->ram[map+4+sub];
    unsigned p=pixel(r,tile,attr,lx&7,ly&7,0),index=y*width+x;
    out[index]=color(r,(attr&7)*4+p,0);opaque[index]=(uint8_t)p;priority[index]=(attr>>7)&1;
}
static void sprite(const Room *r,uint32_t *out,int width,int sx,int sy,unsigned tile,unsigned attr,const int *exclude){
    int height=(r->lcdc&4)?16:8;
    if(sx>=width || sx+8<=0 || sy>=144 || sy+height<=16)return;
    if(height==16)tile&=0xfe;
    for(int dy=0;dy<height;dy++)for(int dx=0;dx<8;dx++){
        int x=sx+dx,y=sy+dy;
        if(x<0||x>=width||y<16||y>=144)continue;
        if(exclude && x>=exclude[0]&&x<exclude[2]&&y>=exclude[1]&&y<exclude[3])continue;
        int py=(attr&0x40)?height-1-dy:dy;
        unsigned p=pixel(r,tile+py/8,attr&~0x40,dx,py&7,1),at=y*width+x;
        if(p && !(opaque[at] && (priority[at] || (attr&0x80))))out[at]=color(r,(attr&7)*4+p,1);
    }
}
static void room_sprites(const Room *r,uint32_t *out,int width,int ox,int oy){
    if(!sprites_enabled)return;
    /* Native OAM is bounded by the 160x128 camera, with at most one tile of
     * overhang. Guard rooms outside that rectangle cannot contribute pixels. */
    if(ox-8>=width || ox+168<=0 || oy-16>=144 || oy+144<=16)return;
    uint8_t overlay_tiles[512]={0};
    for(int page=0;page<16;page++){
        unsigned base=0x1040+page*0x100;
        /* Source INTERAC_ERA_OR_SEASON_INFO (e0) uses screen coordinates.
         * Remove its tiles from every cached world OAM list, then draw the
         * primary interaction once relative to the HUD. */
        if(!r->ram[base] || r->ram[base+1]!=0xe0)continue;
        unsigned pointer=r->ram[base+0x1e]|(r->ram[base+0x1f]<<8);
        size_t at=(OS_BASE_OAM_DATA_BANK+(pointer>>14))*0x4000u+(pointer&0x3fff);
        if(at>=main_ctx->rom_size)continue;
        unsigned count=main_ctx->rom[at++];
        if(count>40 || at+count*4>main_ctx->rom_size)continue;
        for(unsigned i=0;i<count;i++){
            unsigned tile=(r->ram[base+0x1d]+main_ctx->rom[at+i*4+2])&255;
            unsigned attr=r->ram[base+0x1c]^main_ctx->rom[at+i*4+3];
            if(r->lcdc&4)tile&=0xfe;
            unsigned key=tile*16+(attr&15);overlay_tiles[key/8]|=1u<<(key&7);
        }
    }
    for(int slot=39;slot>=0;slot--){
        unsigned a=slot*4,tile=r->oam[a+2],attr=r->oam[a+3];
        int height=(r->lcdc&4)?16:8;
        if(r->oam[a]>=160 || r->oam[a]+height<=32 || r->oam[a+1]>=168)continue;
        /* bank6.loadLinkAndCompanionAnimationFrame_body reserves bank-one
         * tiles 70-7f for Link. A room cache never owns that moving sprite. */
        if((attr&8) && tile>=0x70 && tile<0x80)continue;
        unsigned key=((r->lcdc&4)?tile&0xfe:tile)*16+(attr&15);
        if(overlay_tiles[key/8]&(1u<<(key&7)))continue;
        sprite(r,out,width,ox+(int)r->oam[a+1]-8,oy+(int)r->oam[a]-32,tile,attr,NULL);
    }
}
static void object_sprite(const Room *r,unsigned object,uint32_t *out,int width,int ox,int oy,const int *exclude){
    if(!sprites_enabled)return;
    unsigned base=object-0xc000;
    if(!r->ram[base] || !(r->ram[base+0x1a]&0x80))return;
    unsigned pointer=r->ram[base+0x1e]|(r->ram[base+0x1f]<<8);
    size_t address=(OS_BASE_OAM_DATA_BANK+(pointer>>14))*0x4000u+(pointer&0x3fff);
    if(address>=main_ctx->rom_size)return;
    unsigned count=main_ctx->rom[address++];
    if(!count || count>40 || address+count*4>main_ctx->rom_size)return;
    int x=r->ram[base+0x0d],y=r->ram[base+0x0b];
    unsigned rw=saved(r,OS_wRoomWidth)*8,rh=saved(r,OS_wRoomHeight)*8;
    if(rw<240 && x>=240)x-=256;
    if(rh<240 && y>=240)y-=256;
    if(x< -16||x>(int)rw+16||y< -16||y>(int)rh+16)return;
    for(int i=(int)count-1;i>=0;i--){
        const uint8_t *data=main_ctx->rom+address+i*4;
        sprite(r,out,width,ox+x+(int8_t)data[1]-8,
            oy+y+(int8_t)r->ram[base+0x0f]+(int8_t)data[0]-16,
            (r->ram[base+0x1d]+data[2])&255,r->ram[base+0x1c]^data[3],exclude);
    }
    if(object==0xd000)drawn_link++;
}
static int hud_overlay(const Room *r,unsigned object,uint32_t *out,int width){
    unsigned base=object-0xc000;
    if(!r->ram[base] || !(r->ram[base+0x1a]&0x80))return 0;
    unsigned pointer=r->ram[base+0x1e]|(r->ram[base+0x1f]<<8);
    size_t at=(OS_BASE_OAM_DATA_BANK+(pointer>>14))*0x4000u+(pointer&0x3fff);
    if(at>=main_ctx->rom_size)return 0;
    unsigned count=main_ctx->rom[at++];
    if(!count || count>40 || at+count*4>main_ctx->rom_size)return 0;
    int right=-256;
    for(unsigned i=0;i<count;i++){
        int edge=(int8_t)main_ctx->rom[at+i*4+1];
        if(edge>right)right=edge;
    }
    /* Keep the native lifetime/variant, but replace its horizontal slide
     * with a fixed eight-pixel inset from the actual viewport's right edge. */
    int x=r->ram[base+0x0d];
    if(saved(r,OS_wRoomWidth)*8<240 && x>=240)x-=256;
    object_sprite(r,object,out,width,width-8-right-x,16,NULL);
    return 1;
}
static int local_scene(const Room *r){
    return r->group>=(OS_AGES?4:2) || saved(r,OS_wRoomIsLarge) || (saved(r,OS_wTilesetFlags)&0x3c);
}
static void cached_camera(const Room *r,int width,int *cx,int *cy){
    int extent=world_width(r->group)*160;
    *cx=(r->room&15)*160+(int)saved(r,OS_w1Link_xh)-width/2;
    *cy=(r->room>>4)*128+(int)saved(r,OS_w1Link_yh)-64;
    *cx=width>=extent?(extent-width)/2:clamp(*cx,0,extent-width);
    *cy=clamp(*cy,0,world_height(r->group)*128-128);
}
static int render(GBContext *c,uint32_t *out,int width,const uint32_t *native){
    presentation="native";drawn_link=drawn_hud=interior_rooms=scene_width=0;
    fade_offset=(int8_t)get(c,OS_wThreadStateBuffer+31);fade_bg=fade_obj=0;
    unsigned mode=get(c,OS_wPaletteThread_mode);
    if(mode && mode!=8){
        /* Source paletteThread_calculateFadingPalettes adds a signed offset
         * to each RGB555 component, saturating it separately. Palette source
         * masks preserve selective fades; BG and OBJ need independent masks. */
        fade_bg=c->hram[OS_hCameraY-2-0xff80];fade_obj=c->hram[OS_hCameraY-1-0xff80];
    }
    if(c!=main_ctx || native_view || !enabled ||
        (get(c,OS_wThreadStateBuffer+14)!=2 &&
         (get(c,OS_wThreadStateBuffer+14)!=1 || !w.live)))return 0;
    if(get(c,OS_wOpenedMenuType)){
        presentation="menu";panel(out,width,native,16,144);hud(out,width,native);return 1;
    }
    /* A native fade can switch room identity before graphics/layout are ready.
     * Keep the last complete wide scene until the new room can be captured. */
    Room *active=w.live?find(w.group,w.room):NULL;
    if(!active){presentation="loading";panel(out,width,native,16,144);hud(out,width,native);return 1;}
    if(get(c,OS_wThreadStateBuffer+14)==1 || (room_opening(c) && !mode &&
        (get(c,OS_wScreenTransitionState)!=1 || get(c,OS_wScreenTransitionState+1)!=2 ||
         active->group!=get(c,OS_wActiveGroup) || active->room!=get(c,OS_wActiveRoom)))){
        presentation="curtain";
        for(int i=0;i<width*144;i++)out[i]=native[0];
        hud(out,width,native);return 1;
    }
    int uniform=1;for(int i=1;i<160*144;i++)if(native[i]!=native[0]){uniform=0;break;}
    if(uniform){presentation="fade";for(int i=0;i<width*144;i++)out[i]=native[0];return 1;}
    memset(priority,0,width*144);memset(opaque,0,width*144);
    int cx,cy,bounds[4],joined_count=0;uint8_t members[CACHE]={0};
    if(indoor_small(active))joined_count=component(active,members,bounds);
    if(joined_count>1){
        presentation="interior";interior_rooms=joined_count;scene_width=bounds[2]-bounds[0];
        int px=(active->room&15)*160+saved(active,OS_w1Link_xh);
        int py=(active->room>>4)*128+saved(active,OS_w1Link_yh);
        cx=width>=bounds[2]-bounds[0]?(bounds[0]+bounds[2]-width)/2:clamp(px-width/2,bounds[0],bounds[2]-width);
        cy=clamp(py-64,bounds[1],bounds[3]-128);
        for(int y=16;y<144;y++)for(int x=0;x<width;x++){
            int wx=cx+x,wy=cy+y-16;
            Room *r=wx>=0&&wy>=0?find(active->group,(wy/128)*16+wx/160):NULL;
            out[y*width+x]=0xff000000u;
            if(r && members[r-w.rooms])terrain(r,out,width,x,y,wx%160,wy%128);
        }
        for(int i=0;i<CACHE;i++)if(members[i])room_sprites(&w.rooms[i],out,width,
            (w.rooms[i].room&15)*160-cx,(w.rooms[i].room>>4)*128-cy+16);
        object_sprite(active,0xd000,out,width,(active->room&15)*160-cx,(active->room>>4)*128-cy+16,NULL);
    }else if(local_scene(active)){
        presentation="interior";
        int rw=saved(active,OS_wRoomWidth)*8,rh=saved(active,OS_wRoomHeight)*8;
        interior_rooms=1;scene_width=rw;
        if(rw<16||rw>256||rh<128||rh>256){
            presentation="loading";panel(out,width,native,16,144);hud(out,width,native);return 1;
        }
        cx=width>=rw?(rw-width)/2:clamp((int)saved(active,OS_w1Link_xh)-width/2,0,rw-width);
        cy=clamp(active->camera_y,0,rh-128);
        for(int y=16;y<144;y++)for(int x=0;x<width;x++){
            int lx=cx+x,ly=cy+y-16;
            if(lx<0 || lx>=rw || ly<0 || ly>=rh)out[y*width+x]=0xff000000u;
            else terrain(active,out,width,x,y,lx,ly);
        }
        room_sprites(active,out,width,-cx+active->camera_x,16-cy+active->camera_y);
        int native_bounds[]={active->camera_x-cx,16+active->camera_y-cy,
            active->camera_x-cx+160,16+active->camera_y-cy+128};
        /* Native OAM omits sprites beyond its 160-pixel camera. Expand their
         * original ROM metasprites only into the newly exposed room margins. */
        for(int p=3;p>=0;p--)for(int page=15;page>=0;page--)for(int type=3;type>=0;type--){
            unsigned a=0xd000+page*0x100+type*0x40;
            if(a==0xd000 || (saved(active,a+0x1a)&3)!=(unsigned)p)continue;
            if(type==1 && saved(active,a+1)==0xe0)continue;
            object_sprite(active,a,out,width,-cx,16-cy,native_bounds);
        }
        object_sprite(active,0xd000,out,width,-cx,16-cy,NULL);
    }else{
        presentation="overworld";cached_camera(active,width,&cx,&cy);
        unsigned ww=world_width(active->group),wh=world_height(active->group);
        for(int y=16;y<144;y++)for(int x=0;x<width;x++){
            int wx=cx+x,wy=cy+y-16,rx=wx/160,ry=wy/128;
            Room *r=wx>=0&&wy>=0&&rx<(int)ww&&ry<(int)wh?find(active->group,ry*16+rx):NULL;
            out[y*width+x]=0xff101820u;
            if(r)terrain(r,out,width,x,y,wx%160,wy%128);
        }
        for(unsigned i=0;i<CACHE;i++){
            Room *r=&w.rooms[i];if(r->valid!=1||r->group!=active->group)continue;
            room_sprites(r,out,width,(r->room&15)*160-cx,(r->room>>4)*128-cy+16);
        }
        /* Decode Link once from his live owner. Native OAM clipping must not
         * cut his metasprite at a room boundary or leave pieces in old rooms. */
        object_sprite(active,0xd000,out,width,(active->room&15)*160-cx,(active->room>>4)*128-cy+16,NULL);
    }
    view_camera_x=cx;view_camera_y=cy;
    if(!room_ready(c) && !get(c,OS_wTextIsActive))presentation="transition";
    if(joined_count>1){
        for(int y=16;y<144;y++)for(int x=0;x<width;x++){
            int wx=cx+x,wy=cy+y-16;
            Room *r=wx>=0&&wy>=0?find(active->group,(wy/128)*16+wx/160):NULL;
            if(!r || !members[r-w.rooms])out[y*width+x]=0xff000000u;
        }
    }else if(local_scene(active)){
        int rw=saved(active,OS_wRoomWidth)*8,rh=saved(active,OS_wRoomHeight)*8;
        /* Clip actors and palette fades too: nothing outside the actual room
         * belongs to this interior. HUD and dialog still span the canvas. */
        for(int y=16;y<144;y++)for(int x=0;x<width;x++)
            if(cx+x<0 || cx+x>=rw || cy+y-16<0 || cy+y-16>=rh)out[y*width+x]=0xff000000u;
    }
    hud(out,width,native);
    /* Screen overlays must not be occluded by world tile priority. */
    memset(priority,0,width*144);memset(opaque,0,width*144);
    if(sprites_enabled && hud_enabled)for(int page=0;page<16;page++){
        unsigned a=0xd040+page*0x100;
        if(saved(active,a) && saved(active,a+1)==0xe0 && (saved(active,a+0x1a)&0x80)){
            drawn_hud=hud_overlay(active,a,out,width);break;
        }
    }
    if(get(c,OS_wTextIsActive)){
        presentation="dialog";
        /* Dialogue margins are plain background. Copy the original readable
         * text/cursor once; never repeat its border dots or glyph fragments. */
        for(int y=96;y<144;y++){
            for(int x=0;x<width;x++)out[y*width+x]=0xff000000u;
            memcpy(out+y*width+(width-160)/2,native+y*160,160*sizeof *out);
        }
    }
    if(room_opening(c) && !mode){
        /* Native screenTransitionState1 reveals alternating eight-pixel
         * columns from the center. Scale that aperture across Fit's width,
         * retaining the native frame count instead of holding the old scene. */
        unsigned columns=get(c,OS_wScreenTransitionState+15);
        int left=width/2-(int)(columns/2)*width/20;
        int right=width/2+(int)((columns+1)/2)*width/20;
        for(int y=16;y<144;y++)for(int x=0;x<width;x++)
            if(x<left || x>=right)out[y*width+x]=native[0];
        presentation="curtain";
    }
    return 1;
}
static uint8_t read_override(GBContext *c,uint16_t a,uint8_t value){
    if(c!=main_ctx||simulating||!w.live||!supported(c))return value;
    if(a==OS_wScrollMode && value==4 && c->rom_bank==1 &&
        c->pc>=OS_getNextActiveRoom && c->pc<OS_getNextActiveRoom+4){
        unsigned room=get(c,OS_wActiveRoom),group=get(c,OS_wActiveGroup),dir=get(c,OS_wScreenTransitionDirection)&3;
        int x=room&15,y=room>>4;
        int special=OS_AGES?(group==0&&x<=2&&y>=7&&y<=9):(group==0&&(room==0x40||room==0xc9));
        if(dir==0)y--;if(dir==1)x++;if(dir==2)y++;if(dir==3)x--;
        Room *from=find(group,room),*dest=x>=0&&x<world_width(group)&&y>=0&&y<world_height(group)?find(group,y*16+x):NULL;
        if(!special && from && dest && (!local_scene(from)||joined(from,dest,dir)))return 0;
    }
    if(!ordinary(c))return value;
    if(a==OS_wScreenTransitionBoundaryX)return 159;
    if(a==OS_wScreenTransitionBoundaryY)return 127;
    return value;
}
static uint8_t immediate(GBContext *c,uint8_t bank,uint16_t pc,uint8_t value){
    if(c==main_ctx && !simulating && w.live && ordinary(c) && bank==1 && value==5 &&
        pc>=OS_screenTransitionState2 && pc<OS_screenTransitionState2_transitionUp){
        Room *from=find(get(c,OS_wActiveGroup),get(c,OS_wActiveRoom));
        if(from && !local_scene(from))return 0;
        if(from)for(unsigned dir=0;dir<4;dir++){
            int nr=neighbor(from->room,dir);
            if(nr>=0 && joined(from,find(from->group,nr),dir))return 0;
        }
    }
    return value;
}
static void prepare_view(GBContext *c,Room *active,int running){
    if(local_scene(active)){if(indoor_small(active))prepare_indoor(active,running);return;}
    unsigned group=active->group,room=active->room;
    int cx,cy;camera(c,gb_custom_width,&cx,&cy);
    int radius=(gb_custom_width+319)/320+1;
    for(int dy=-1;dy<=1;dy++)for(int dx=-radius;dx<=radius;dx++){
        int x=(room&15)+dx,y=(room>>4)+dy;
        if(x<0||x>=world_width(group)||y<0||y>=world_height(group)||(!dx&&!dy))continue;
        Room *r=slot(group,y*16+x);
        if(r->valid!=1){if(r->valid==2 && w.frame-r->age<600)continue;if(!initialize(r))continue;}
        else if(running && x*160<cx+gb_custom_width && (x+1)*160>cx && y*128<cy+128 && (y+1)*128>cy)tick(r);
    }
}
void oracle_world_init(GBContext *c){
    main_ctx=c;reset(c);
    const OracleModSettings *mods=oracle_mod_settings();enabled=mods->widescreen;
    const char *setting=getenv("ORACLE_WORLD");if(setting && !strcmp(setting,"0"))enabled=0;
    gb_custom_render=render;gb_custom_reset=reset;gb_custom_read_override=read_override;
    gbrt_imm_override_hook=immediate;gb_custom_requested_width=enabled?mods->width:0;
    gb_snapshot_set_extension(&extension);
}
void oracle_world_step(GBContext *c){
    if(c!=main_ctx || simulating || !enabled)return;
    w.frame++;
    unsigned game=get(c,OS_wThreadStateBuffer+14);
    if(game!=2){
        /* Source runGameLogic: state 1 is loadingRoom, so retain its complete
         * scene. State 0 initializes a new session; save/quit returns there
         * too. Those paths must relinquish cached gameplay to native UI. */
        if(game!=1)reset(c);
        return;
    }
    int group=get(c,OS_wActiveGroup),room=get(c,OS_wActiveRoom),modifier=get(c,OS_wRoomStateModifier);
    if(room_opening(c) && group<8 &&
        (get(c,OS_wRoomWidth)==20 || get(c,OS_wRoomWidth)==30) &&
        (get(c,OS_wRoomHeight)==16 || get(c,OS_wRoomHeight)==22)){
        /* Layout and tile graphics are complete before the native VRAM-map
         * curtain opens. Capture the destination now, not after all 32
         * column updates, and keep neighboring actors frozen while opening. */
        Room *active=slot(group,room);capture(active,c);
        w.group=group;w.room=room;w.modifier=modifier;w.live=1;
        prepare_view(c,active,0);return;
    }
    if(room_ready(c) && (get(c,OS_wTextIsActive)||get(c,OS_wDisabledObjects))){
        /* Native dialogue can animate its speaker while Link and neighbors
         * are frozen. Keep the primary actors/camera current, including a
         * fairy that becomes visible on the same frame she opens her text. */
        Room *active=slot(group,room);capture(active,c);
        w.group=group;w.room=room;w.modifier=modifier;w.live=1;return;
    }
    if(!supported(c)){
        if(room_ready(c) && group<8){
            Room *active=slot(group,room);capture(active,c);
            w.group=group;w.room=room;w.modifier=modifier;w.live=1;
        }
        return;
    }
    if(!ordinary(c) && !(w.live && get(c,OS_wScrollMode)==4 && get(c,OS_wScreenTransitionState)==3))return;
    Room *prior=find(group,room);
    if(!OS_AGES && prior && prior->modifier!=modifier){
        for(int i=0;i<CACHE;i++)if(w.rooms[i].group==group)w.rooms[i].valid=0;
    }
    if(group!=w.group){
        /* A door changes the active owner, not the identity of every prepared
         * room. Retain independent groups across portal round trips. */
        w.group=group;w.modifier=modifier;w.room=room;
    }
    /* The original hazard/ledge/direction checks authorize the crossing. */
    if(w.live && get(c,OS_wScrollMode)==4 && get(c,OS_wScreenTransitionState)==3 &&
        !get(c,OS_wOpenedMenuType) && !get(c,OS_wTextIsActive)){
        unsigned direction=get(c,OS_wScreenTransitionDirection)&3;
        int x=room&15,y=room>>4,nx=x,ny=y;
        if(direction==0)ny--;if(direction==1)nx++;if(direction==2)ny++;if(direction==3)nx--;
        int special=OS_AGES?(group==0&&x>=0&&x<=2&&y>=7&&y<=9):(group==0&&(room==0x40||room==0xc9));
        if(!special && nx>=0&&nx<world_width(group)&&ny>=0&&ny<world_height(group)){
            Room *dest=find(group,ny*16+nx);
            Room *from=find(group,room);
            if(dest && from && (!local_scene(from)||joined(from,dest,direction))){
                Room *old=slot(group,room);capture(old,c);
                if(enter(c,dest,direction))w.handoffs++;
                group=get(c,OS_wActiveGroup);room=get(c,OS_wActiveRoom);
                modifier=get(c,OS_wRoomStateModifier);
                w.room=room;w.modifier=modifier;
            }
        }
    }
    if(!ordinary(c))return;
    w.live=1;w.room=room;w.modifier=modifier;
    uint32_t progress=2166136261u;
    for(unsigned i=0;i<16;i++)progress=(progress^get(c,OS_wGlobalFlags+i))*16777619u;
    for(unsigned i=0;i<8;i++)progress=(progress^get(c,OS_wObtainedTreasureFlags+i))*16777619u;
    for(unsigned i=0;i<512;i++)progress=(progress^(get(c,OS_wGroup0RoomFlags+i)&~0x10u))*16777619u;
    if(progress_hash && progress_hash!=progress)
        for(unsigned i=0;i<CACHE;i++)if(w.rooms[i].group!=group || w.rooms[i].room!=room)w.rooms[i].valid=0;
    progress_hash=progress;
    Room *active=slot(group,room);capture(active,c);
    prepare_view(c,active,1);
}
int oracle_world_debug(const char *cmd,int id,const char *json){
    if(!strcmp(cmd,"oracle_world_hash")){
        uint64_t hash=14695981039346656037ull;const uint8_t *bytes=(const uint8_t*)&w;
        for(size_t n=0;n<sizeof w;n++)hash=(hash^bytes[n])*1099511628211ull;
        gb_debug_server_send_fmt("{\"id\":%d,\"ok\":true,\"hash\":\"%016llx\"}",id,(unsigned long long)hash);return 1;
    }
    if(!strcmp(cmd,"oracle_view")){
        char flag[16];if(gb_debug_json_get(json,"sprites",flag,sizeof flag))sprites_enabled=atoi(flag)!=0;
        if(gb_debug_json_get(json,"hud",flag,sizeof flag))hud_enabled=atoi(flag)!=0;
        gb_debug_server_send_fmt("{\"id\":%d,\"ok\":true,\"presentation\":\"%s\",\"width\":%d,\"room_width\":%u,\"room_height\":%u,\"drawn_link\":%u,\"camera_x\":%d,\"camera_y\":%d,\"scene_group\":%d,\"scene_room\":%d,\"interior_rooms\":%u,\"scene_width\":%u,\"hud_overlays\":%u}",
            id,presentation,gb_custom_width,get(main_ctx,OS_wRoomWidth)*8,get(main_ctx,OS_wRoomHeight)*8,drawn_link,view_camera_x,view_camera_y,w.group,w.room,interior_rooms,scene_width,drawn_hud);return 1;
    }
    if(strcmp(cmd,"oracle_world"))return 0;
    char value[32];
    if(gb_debug_json_get(json,"reset",value,sizeof value) && atoi(value))reset(main_ctx);
    if(gb_debug_json_get(json,"native",value,sizeof value))native_view=atoi(value)!=0;
    if(gb_debug_json_get(json,"width",value,sizeof value)){
        int n=atoi(value);if(n==-1 || (n>=160&&n<=GB_CUSTOM_MAX_WIDTH))gb_custom_requested_width=n;
    }
    unsigned rooms=0,actors=0;
    for(unsigned i=0;i<CACHE;i++)if(w.rooms[i].valid==1){rooms++;for(unsigned p=0;p<16;p++)if(w.rooms[i].ram[0x1080+p*0x100])actors++;}
    gb_debug_server_send_fmt("{\"id\":%d,\"ok\":true,\"enabled\":%d,\"live\":%d,\"width\":%d,\"rooms\":%u,\"actors\":%u,\"ticks\":%u,\"handoffs\":%u,\"failures\":%u,\"neighbor_fallbacks\":%llu,\"neighbor_interpreter_instructions\":%llu,\"neighbor_unimplemented\":%u}",
        id,enabled,w.live,gb_custom_width,rooms,actors,w.ticks,w.handoffs,w.failures,
        (unsigned long long)(scratch?scratch->total_dispatch_fallbacks:0),
        (unsigned long long)(scratch?scratch->total_interpreter_instructions:0),scratch?scratch->has_unimplemented_interpreter_opcode:0);return 1;
}
