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
    uint8_t ram[0x8000], vram[0x4000], oam[160], bg[64], obj[64], lcdc;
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
static unsigned get(const GBContext *c,unsigned a){return c->wram[a-0xc000];}
static void put(GBContext *c,unsigned a,unsigned v){c->wram[a-0xc000]=(uint8_t)v;}
static int clamp(int n,int lo,int hi){return n<lo?lo:n>hi?hi:n;}
static int world_width(unsigned group){return OS_AGES?OS_OVERWORLD_WIDTH:group==1?11:OS_OVERWORLD_WIDTH;}
static int world_height(unsigned group){return OS_AGES?OS_OVERWORLD_HEIGHT:group==1?8:OS_OVERWORLD_HEIGHT;}
static void camera(GBContext *c,int width,int *x,int *y){
    int room=get(c,OS_wActiveRoom),group=get(c,OS_wActiveGroup),extent=world_width(group)*160;
    *x=(room&15)*160+(int)get(c,OS_w1Link_xh)-width/2;
    *y=(room>>4)*128+(int)get(c,OS_w1Link_yh)-64;
    *x=width>=extent?(extent-width)/2:clamp(*x,0,extent-width);
    *y=clamp(*y,0,world_height(group)*128-128);
}
static int supported(GBContext *c){
    unsigned flags=get(c,OS_wTilesetFlags);
    return get(c,OS_wThreadStateBuffer+14)==2 && get(c,OS_wActiveGroup)<(OS_AGES?4:2) &&
        !get(c,OS_wRoomIsLarge) && !(flags&0x3c);
}
static int ordinary(GBContext *c){
    return supported(c) && get(c,OS_wThreadStateBuffer+15)==1 &&
        !get(c,OS_wOpenedMenuType) && !get(c,OS_wTextIsActive) &&
        !get(c,OS_wWarpTransition2) && !get(c,OS_wDisabledObjects) &&
        get(c,OS_wScrollMode)==1 && get(c,OS_wScreenTransitionState)==2;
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
    r->lcdc=p->lcdc;r->valid=1;r->modifier=get(c,OS_wRoomStateModifier);r->age=w.frame;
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
    put(c,OS_w1Link_state,1);put(c,0xd000,1);put(c,0xd01a,0);put(c,0xd024,0);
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
    if(v->version!=1 || v->group< -1 || v->group>(OS_AGES?3:1) || v->room< -1 || v->room>255)return false;
    for(unsigned i=0;i<CACHE;i++)if(v->rooms[i].valid>2 || v->rooms[i].group>(OS_AGES?3:1))return false;
    return true;
}
static void state_restore(GBContext *c,const void *data,size_t n){if(c==main_ctx && n==sizeof w)memcpy(&w,data,n);}
static const GBSnapshotExtension extension={"oracle-world",1,state_size,state_save,state_valid,state_restore};

static uint32_t color(const uint8_t *p,unsigned index){
    unsigned c=p[index*2]|(p[index*2+1]<<8);
    return 0xff000000u|((c&31)*255/31<<16)|(((c>>5)&31)*255/31<<8)|(((c>>10)&31)*255/31);
}
static unsigned pixel(const Room *r,unsigned tile,unsigned attr,int x,int y,int obj){
    if(attr&0x20)x=7-x;if(attr&0x40)y=7-y;
    unsigned base=obj || (r->lcdc&0x10)?tile*16:0x1000+(int8_t)tile*16;
    base+=((attr&8)?0x2000:0)+y*2;
    return ((r->vram[base]>>(7-x))&1)|(((r->vram[base+1]>>(7-x))&1)<<1);
}
static int render(GBContext *c,uint32_t *out,int width,const uint32_t *native){
    if(c!=main_ctx || native_view || !enabled || !w.live || !ordinary(c))return 0;
    int room=get(c,OS_wActiveRoom),group=get(c,OS_wActiveGroup);
    int cx,cy;camera(c,width,&cx,&cy);
    unsigned world_w=world_width(group),world_h=world_height(group);
    memset(priority,0,width*144);memset(opaque,0,width*144);
    for(int y=16;y<144;y++)for(int x=0;x<width;x++){
        int wx=cx+x,wy=cy+y-16,rx=wx/160,ry=wy/128;
        Room *r=wx>=0&&wy>=0&&rx<(int)world_w&&ry<(int)world_h?find(group,ry*16+rx):NULL;
        unsigned index=y*width+x;out[index]=0xff101820u;
        if(!r)continue;
        int lx=wx%160,ly=wy%128;
        /* The loader expands the packed ten-column source into a 16-column
         * working layout, including the six off-room padding cells. */
        unsigned metatile=r->ram[0xf00+(ly/16)*16+lx/16];
        unsigned sub=((ly&8)?2:0)+((lx&8)?1:0),map=0x3000+metatile*8;
        unsigned tile=r->ram[map+sub],attr=r->ram[map+4+sub];
        unsigned p=pixel(r,tile,attr,lx&7,ly&7,0);
        out[index]=color(r->bg,(attr&7)*4+p);opaque[index]=(uint8_t)p;priority[index]=(attr>>7)&1;
    }
    /* Each room contributes its native OAM list in world coordinates. */
    for(unsigned i=0;i<CACHE;i++){
        Room *r=&w.rooms[i];if(r->valid!=1||r->group!=group)continue;
        int ox=(r->room&15)*160-cx,oy=(r->room>>4)*128-cy+16;
        for(int slot=39;slot>=0;slot--){
            unsigned a=slot*4,tile=r->oam[a+2],attr=r->oam[a+3];
            int sx=ox+(int)r->oam[a+1]-8,sy=oy+(int)r->oam[a]-32;
            int height=(r->lcdc&4)?16:8;
            /* $e0 hides unused native OAM entries. Never resurrect them in a
             * neighboring room, or turn status-bar sprites into world actors. */
            if(r->oam[a]>=160 || r->oam[a]+height<=32 || r->oam[a+1]>=168 ||
                sx>=width||sx+8<=0||sy>=144||sy+height<=16)continue;
            if(height==16)tile&=0xfe;
            for(int dy=0;dy<height;dy++)for(int dx=0;dx<8;dx++){
                int x=sx+dx,y=sy+dy;if(x<0||x>=width||y<16||y>=144 ||
                    x<ox||x>=ox+160||y<oy||y>=oy+128)continue;
                int py=(attr&0x40)?height-1-dy:dy;
                unsigned p=pixel(r,tile+py/8,attr&~0x40,dx,py&7,1),at=y*width+x;
                if(p && !(opaque[at] && (priority[at] || (attr&0x80))))out[at]=color(r->obj,(attr&7)*4+p);
            }
        }
    }
    /* Keep the original status bar, centered at its native readable size. */
    for(int y=0;y<16;y++){
        for(int x=0;x<width;x++)out[y*width+x]=native[y*160];
        memcpy(out+y*width+(width-160)/2,native+y*160,160*sizeof *out);
    }
    return 1;
}
static uint8_t read_override(GBContext *c,uint16_t a,uint8_t value){
    if(c!=main_ctx||simulating||!w.live)return value;
    if(a==OS_wScrollMode && value==4 && c->rom_bank==1 &&
        c->pc>=OS_getNextActiveRoom && c->pc<OS_getNextActiveRoom+4){
        unsigned room=get(c,OS_wActiveRoom),group=get(c,OS_wActiveGroup),dir=get(c,OS_wScreenTransitionDirection)&3;
        int x=room&15,y=room>>4;
        int special=OS_AGES?(group==0&&x<=2&&y>=7&&y<=9):(group==0&&(room==0x40||room==0xc9));
        if(dir==0)y--;if(dir==1)x++;if(dir==2)y++;if(dir==3)x--;
        if(!special && x>=0&&x<world_width(group)&&y>=0&&y<world_height(group) && find(group,y*16+x))return 0;
    }
    if(!ordinary(c))return value;
    if(a==OS_wScreenTransitionBoundaryX)return 159;
    if(a==OS_wScreenTransitionBoundaryY)return 127;
    return value;
}
static uint8_t immediate(GBContext *c,uint8_t bank,uint16_t pc,uint8_t value){
    if(c==main_ctx && !simulating && w.live && ordinary(c) && bank==1 && value==5 &&
        pc>=OS_screenTransitionState2 && pc<OS_screenTransitionState2_transitionUp)return 0;
    return value;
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
    int group=get(c,OS_wActiveGroup),room=get(c,OS_wActiveRoom),modifier=get(c,OS_wRoomStateModifier);
    if(!supported(c)){w.live=0;w.group=-1;return;}
    if(group!=w.group || (!OS_AGES && modifier!=w.modifier && room==w.room)){
        reset(c);w.group=group;w.modifier=modifier;w.room=room;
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
            if(dest){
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
    int cx,cy;camera(c,gb_custom_width,&cx,&cy);
    int radius=(gb_custom_width+319)/320+1;
    for(int dy=-1;dy<=1;dy++)for(int dx=-radius;dx<=radius;dx++){
        int x=(room&15)+dx,y=(room>>4)+dy;
        if(x<0||x>=world_width(group)||y<0||y>=world_height(group)||(!dx&&!dy))continue;
        Room *r=slot(group,y*16+x);
        if(r->valid!=1){if(r->valid==2 && w.frame-r->age<600)continue;if(!initialize(r))continue;}
        /* Preload a guard ring for crossings, but spend native AI/PPU work on
         * the rooms the camera actually exposes. Geometry and activity use
         * the same world rectangle, including vertical seam slivers. */
        else if(x*160<cx+gb_custom_width && (x+1)*160>cx && y*128<cy+128 && (y+1)*128>cy)tick(r);
    }
}
int oracle_world_debug(const char *cmd,int id,const char *json){
    if(!strcmp(cmd,"oracle_world_hash")){
        uint64_t hash=14695981039346656037ull;const uint8_t *bytes=(const uint8_t*)&w;
        for(size_t n=0;n<sizeof w;n++)hash=(hash^bytes[n])*1099511628211ull;
        gb_debug_server_send_fmt("{\"id\":%d,\"ok\":true,\"hash\":\"%016llx\"}",id,(unsigned long long)hash);return 1;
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
