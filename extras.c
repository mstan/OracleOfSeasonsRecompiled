#include "game_extras.h"
#include "gbrt.h"
#include "gb_debug_json.h"
#include "reference/oracle_symbols.h"
#include "oracle_world.h"
#include "oracle_mods.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static GBContext *machine;
static int invulnerable, weak_enemies;
/* All object definitions in the upstream disassembly refer to WRAM bank 1,
 * regardless of the SVBK value at the host's VBlank observation boundary. */
static unsigned read8(unsigned addr) { return machine->wram[addr-0xc000]; }
static void write8(unsigned addr, unsigned value) { machine->wram[addr-0xc000]=(uint8_t)value; }
static int number(const char *json, const char *key, int fallback) {
    char value[32], *end;
    if (!gb_debug_json_get(json,key,value,sizeof value)) return fallback;
    long result=strtol(value,&end,0);
    return *end || result < -1 || result > 65535 ? -1 : (int)result;
}
static void error(int id,const char *message) {
    gb_debug_server_send_fmt("{\"id\":%d,\"ok\":false,\"error\":\"%s\"}",id,message);
}
const char *game_get_name(void) { return OS_AGES ? "The Legend of Zelda: Oracle of Ages" : "The Legend of Zelda: Oracle of Seasons"; }
const RecompLauncherCModProvider *game_get_mods(const char *dir) { return oracle_mod_provider(dir); }
uint32_t game_get_expected_crc32(void) { return OS_AGES ? 0x3800a387u : 0xd7e9f5d7u; }
void game_on_init(GBContext *ctx) { machine=ctx; oracle_world_init(ctx); }
void game_post_frame(GBContext *ctx) { oracle_world_step(ctx); }
void game_on_frame(GBContext *ctx) {
    if(ctx!=machine || read8(OS_wThreadStateBuffer+14)!=2) return;
    if(invulnerable) {
        write8(OS_wLinkHealth,read8(OS_wLinkMaxHealth));
        /* Refill health without holding invincibility forever: several real
         * encounter preludes wait for Link to become vulnerable. */
    }
    if(weak_enemies) for(unsigned page=0;page<16;page++) {
        unsigned enemy=0xd080+page*0x100;
        /* ObjectStruct health is +$29. Never set a death/completion flag;
         * the original item collision and boss logic must deliver the hit. */
        if(read8(enemy) && read8(enemy+4)>=8 && read8(enemy+0x29)>1 && read8(enemy+0x29)<0x80)
            write8(enemy+0x29,1);
    }
}
void game_fill_frame_record(GBFrameRecord *r) {
    if(!machine) return;
    const unsigned fields[]={OS_wThreadStateBuffer+14,OS_wThreadStateBuffer+15,OS_wActiveGroup,OS_wActiveRoom,
        OS_wRoomStateModifier,OS_wScrollMode,OS_wMenuLoadState,OS_wTextIsActive,OS_w1Link_xh,OS_w1Link_yh,
        OS_w1Link_state,OS_wLinkHealth,OS_wNumEnemies,OS_wScreenTransitionState};
    for(unsigned i=0;i<sizeof fields/sizeof *fields;i++)r->game_data[i]=(uint8_t)read8(fields[i]);
}
int game_handle_debug_cmd(const char *cmd,int id,const char *json) {
    if(oracle_world_debug(cmd,id,json))return 1;
    if(!machine)return 0;
    if(!strcmp(cmd,"oracle_control")) {
        gb_debug_server_send_fmt("{\"id\":%d,\"ok\":true,\"menu_disabled\":%u,\"collision_menu_disabled\":%u,\"disabled_objects\":%u,\"death\":%u,\"palette\":%u,\"intro_flags\":%u}",id,
            read8(OS_wMenuDisabled),read8(OS_wDisableLinkCollisionsAndMenu),read8(OS_wDisabledObjects),read8(OS_wLinkDeathTrigger),read8(OS_wPaletteThread_mode),read8(OS_wGlobalFlags+1));return 1;
    }
    if(!strcmp(cmd,"oracle_actors")) {
        char out[8192];int n=snprintf(out,sizeof out,"{\"id\":%d,\"ok\":true,\"enemies\":[",id),first=1;
        for(unsigned page=0;page<16;page++) {
            unsigned a=0xd080+page*0x100;if(!read8(a))continue;
            n+=snprintf(out+n,sizeof out-(size_t)n,"%s{\"slot\":%u,\"id\":%u,\"subid\":%u,\"state\":%u,\"x\":%u,\"y\":%u,\"health\":%u}",first?"":",",page,read8(a+1),read8(a+2),read8(a+4),read8(a+0xd),read8(a+0xb),read8(a+0x29));first=0;
        }
        snprintf(out+n,sizeof out-(size_t)n,"]}");gb_debug_server_send_line(out);return 1;
    }
    if(!strcmp(cmd,"oracle_damage")) {
        int slot=number(json,"slot",-1),amount=number(json,"amount",1);
        if(slot<0||slot>15||amount<1||amount>255){error(id,"invalid enemy slot or damage");return 1;}
        unsigned a=0xd080+(unsigned)slot*0x100,health=read8(a+0x29);
        if(!read8(a)){error(id,"enemy slot is empty");return 1;}
        /* QA damage bypasses weapon prerequisites, not death handlers or room
         * completion flags. Report it separately from real weapon damage. */
        write8(a+0x29,health>(unsigned)amount?health-(unsigned)amount:0);
        gb_debug_server_send_fmt("{\"id\":%d,\"ok\":true,\"bypass\":\"weapon prerequisites\",\"health_before\":%u,\"health_after\":%u}",id,health,read8(a+0x29));return 1;
    }
    if(!strcmp(cmd,"oracle_position")) {
        int x=number(json,"x",80),y=number(json,"y",72);
        if(x<0||x>255||y<0||y>255||read8(OS_wOpenedMenuType)||read8(OS_wTextIsActive)){error(id,"invalid position or modal scene");return 1;}
        write8(OS_w1Link_xh,x);write8(OS_w1Link_yh,y);
        gb_debug_server_send_fmt("{\"id\":%d,\"ok\":true}",id);return 1;
    }
    if(!strcmp(cmd,"oracle_state")) {
        gb_debug_server_send_fmt("{\"id\":%d,\"ok\":true,\"game_state\":%u,\"cutscene\":%u,\"group\":%u,\"room\":%u,\"modifier\":%u,\"scroll\":%u,\"transition\":%u,\"menu\":%u,\"menu_state\":%u,\"text\":%u,\"link\":{\"state\":%u,\"x\":%u,\"y\":%u,\"health\":%u},\"enemies\":%u,\"invulnerable\":%d,\"weak_enemies\":%d}",
            id,read8(OS_wThreadStateBuffer+14),read8(OS_wThreadStateBuffer+15),read8(OS_wActiveGroup),read8(OS_wActiveRoom),
            read8(OS_wRoomStateModifier),read8(OS_wScrollMode),read8(OS_wScreenTransitionState),read8(OS_wOpenedMenuType),
            read8(OS_wMenuActiveState),read8(OS_wTextIsActive),read8(OS_w1Link_state),read8(OS_w1Link_xh),read8(OS_w1Link_yh),
            read8(OS_wLinkHealth),read8(OS_wNumEnemies),invulnerable,weak_enemies);
        return 1;
    }
    if(!strcmp(cmd,"oracle_cheats")) {
        int health=number(json,"invulnerable",invulnerable), weak=number(json,"weak_enemies",weak_enemies);
        if(health<0||health>1||weak<0||weak>1){error(id,"cheats must be 0 or 1");return 1;}
        invulnerable=health;weak_enemies=weak;
        gb_debug_server_send_fmt("{\"id\":%d,\"ok\":true}",id);return 1;
    }
    if(!strcmp(cmd,"oracle_teleport")) {
        int group=number(json,"group",-1), room=number(json,"room",-1), x=number(json,"x",80), y=number(json,"y",72);
        if(group<0||group>7||room<0||room>255||x<0||x>255||y<0||y>255){error(id,"invalid warp destination");return 1;}
        if(read8(OS_wThreadStateBuffer+14)!=2||read8(OS_wOpenedMenuType)||read8(OS_wTextIsActive)) {
            error(id,"warp requires gameplay with menus and dialogue closed");return 1;
        }
        write8(OS_wWarpDestGroup,0x80|group);write8(OS_wWarpDestRoom,room);
        write8(OS_wWarpTransition,0x84);write8(OS_wWarpDestPos,(y&0xf0)|(x>>4));write8(OS_wWarpTransition2,1);
        gb_debug_server_send_fmt("{\"id\":%d,\"ok\":true,\"queued\":true}",id);return 1;
    }
    return 0;
}
