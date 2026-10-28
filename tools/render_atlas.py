"""Render full overworld atlases from the native loader's RAM, VRAM and palettes.

This captures layouts/actors, not full-room mechanics or simultaneous simulation.
All guest state and prerequisites belong to an isolated disposable QA instance.
"""
import argparse,hashlib,json,os,time
from datetime import datetime,timezone
from pathlib import Path
from PIL import Image
from oracle_qa import Session

RENDERING_VERSION='native-atlas-v2'
natzu=set(range(0x46,0x4d))|set(range(0x56,0x5d))|set(range(0x69,0x6d))|set(range(0x79,0x7c))

def title_worlds(ages):
 return ([('ages-present',0,14,14,None),('ages-past',1,14,14,None)] if ages else
  [('seasons-'+name,0,16,16,i) for i,name in enumerate(['spring','summer','autumn','winter'])]+[('seasons-subrosia',1,11,8,None)])

def select_worlds(worlds,names):
 if not names:return worlds
 selected=set(names);available={world[0] for world in worlds}
 unknown=selected-available
 if unknown:raise ValueError('Unknown world(s): '+', '.join(sorted(unknown))+'; valid worlds: '+', '.join(world[0] for world in worlds))
 return [world for world in worlds if world[0] in selected]

def room_warp_position(ages,group,room):
 return 0x11 if not ages and group==0 and room==0xda else 0x55

def sha256(path):
 digest=hashlib.sha256()
 with Path(path).open('rb') as stream:
  for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
 return digest.hexdigest()

def save_json(path,value):
 path=Path(path);temporary=path.with_name(path.name+'.tmp')
 temporary.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
 os.replace(temporary,path)

def save_png(path,image):
 path=Path(path);temporary=path.with_name(path.name+'.tmp')
 image.save(temporary,format='PNG');os.replace(temporary,path)

class RoomCache:
 """EXE changes may reuse captures, but never change their producer identity.

 Bump RENDERING_VERSION or use a separate cache after behavior changes. The
 current EXE is intentionally outside the key to permit annotation-only builds.
 """
 def __init__(self,root,contract):
  # JSON normalization keeps tuple world definitions equal after a reload.
  contract=json.loads(json.dumps(contract));self.contract=contract
  encoded=json.dumps(contract,sort_keys=True,separators=(',',':')).encode()
  self.key=hashlib.sha256(encoded).hexdigest();self.path=Path(root)/self.key
  self.path.mkdir(parents=True,exist_ok=True)
  manifest=self.path/'manifest.json'
  if manifest.exists():
   if json.loads(manifest.read_text(encoding='utf-8'))!=contract:
    raise ValueError('Atlas cache manifest does not match its key')
  else:save_json(manifest,contract)

 def paths(self,world,room):
  folder=self.path/world
  return folder/f'{room:02x}.png',folder/f'{room:02x}.json'

 def load(self,world,group,room,expected,position=0x55):
  image_path,metadata_path=self.paths(world,room)
  if not image_path.exists() and not metadata_path.exists():return None,None
  try:
   metadata=json.loads(metadata_path.read_text(encoding='utf-8'))
   if (metadata['cache_key']!=self.key or metadata['world']!=world or
       metadata['group']!=group or metadata['room']!=room or
       metadata['expected_modifier']!=expected or metadata['complete'] is not True):
    raise ValueError('room cache identity/settings mismatch')
   row=metadata['capture']
   # Legacy captures used the default $55. Validate this room independently
   # of the unchanged global contract so good earlier captures stay reusable.
   recorded_position=row.get('warp_position',0x55)
   if recorded_position!=position or metadata.get('warp_position',recorded_position)!=position:
    raise ValueError('room cache warp position mismatch')
   if (row['group']!=group or row['actual_room']!=room or row['palette'] or
       row['transition']!=2 or row['scroll'] not in self.contract['prerequisites'].get('asset_scroll_modes',[1]) or row['warp'] or
       (expected is not None and row['modifier']!=expected)):
    raise ValueError('room cache does not record a settled native capture')
   producer=metadata['producer_exe_sha256']
   if not isinstance(metadata['producer_session_out'],str) or not isinstance(metadata['captured_utc'],str):
    raise ValueError('room cache capture provenance is invalid')
   if len(producer)!=64 or any(c not in '0123456789abcdef' for c in producer):
    raise ValueError('room cache producer EXE identity is invalid')
   if sha256(image_path)!=metadata['png_sha256']:
    raise ValueError('room cache PNG hash mismatch')
   with Image.open(image_path) as source:
    source.load()
    if source.size!=(160,128) or source.mode!='RGB':raise ValueError('room cache PNG format mismatch')
    image=source.copy()
   return (image,metadata),None
  except (OSError,ValueError,KeyError,TypeError) as error:
   return None,str(error)

 def store(self,world,group,room,expected,image,row,producer,out):
  image_path,metadata_path=self.paths(world,room);image_path.parent.mkdir(parents=True,exist_ok=True)
  save_png(image_path,image)
  metadata=dict(cache_key=self.key,world=world,group=group,room=room,
   expected_modifier=expected,warp_position=row['warp_position'],complete=True,capture=dict(row),
   producer_exe_sha256=producer,producer_session_out=str(out),
   captured_utc=datetime.now(timezone.utc).isoformat(),png_sha256=sha256(image_path))
  # Metadata is the commit marker: an interrupted PNG write cannot become a hit.
  save_json(metadata_path,metadata)
  return metadata

def rgb(p,index):
 c=p[index*2]|p[index*2+1]<<8
 return tuple(((c>>s)&31)*255//31 for s in [0,5,10])

def pixel(vram,tile,attr,x,y,obj,lcdc):
 if attr&32:x=7-x
 if attr&64:y=7-y
 base=tile*16 if obj or lcdc&16 else 4096+(tile if tile<128 else tile-256)*16
 base+=(8192 if attr&8 else 0)+y*2
 return ((vram[base]>>(7-x))&1)|(((vram[base+1]>>(7-x))&1)<<1)

def room_image(data,rom,oam_bank):
 vram,mapping,layout,objects,oam,bg,obj,lcdc=data
 im=Image.new('RGB',(160,128));priority=bytearray(160*128);opaque=bytearray(160*128)
 colors=[rgb(bg,i) for i in range(32)];objcolors=[rgb(obj,i) for i in range(32)]
 pixels=im.load()
 for y in range(128):
  for x in range(160):
   at=layout[(y//16)*16+x//16]*8;sub=(2 if y&8 else 0)+(1 if x&8 else 0)
   tile,attr=mapping[at+sub],mapping[at+4+sub]
   value=pixel(vram,tile,attr,x&7,y&7,False,lcdc);index=y*160+x
   pixels[x,y]=colors[(attr&7)*4+value];priority[index]=bool(attr&128);opaque[index]=value
 overlay=set()
 for page in range(16):
  b=page*256+64
  if not objects[b] or objects[b+1]!=224:continue
  pointer=objects[b+30]|objects[b+31]<<8
  at=(oam_bank+(pointer>>14))*16384+(pointer&16383)
  if at>=len(rom):continue
  count=rom[at];at+=1
  if count>40 or at+count*4>len(rom):continue
  for i in range(count):
   tile=(objects[b+29]+rom[at+i*4+2])&255;attr=objects[b+28]^rom[at+i*4+3]
   overlay.add((tile&254 if lcdc&4 else tile,attr&15))
 for slot in range(39,-1,-1):
  sy,sx,tile,attr=oam[slot*4:slot*4+4];sy-=32;sx-=8;height=16 if lcdc&4 else 8
  if sy>=128 or sy+height<=0 or sx>=160 or sx+8<=0:continue
  if attr&8 and 112<=tile<128:continue  # One atlas, no per-room Link clones.
  if height==16:tile&=254
  if (tile,attr&15) in overlay:continue
  for dy in range(height):
   for dx in range(8):
    x,y=sx+dx,sy+dy
    if not(0<=x<160 and 0<=y<128):continue
    py=height-1-dy if attr&64 else dy
    value=pixel(vram,tile+py//8,attr&~64,dx,py&7,True,lcdc);index=y*160+x
    if value and not(opaque[index] and (priority[index] or attr&128)):pixels[x,y]=objcolors[(attr&7)*4+value]
 return im

def render(a):
 ages='Ages' in str(a.game.resolve())
 game_id='ages' if ages else 'seasons'
 worlds=title_worlds(ages)
 selected_worlds=select_worlds(worlds,getattr(a,'world',None))
 out=a.out.resolve();state_path=a.state.resolve()
 cache_root=(a.cache or out.parent/(game_id+'-atlas-cache')).resolve()
 if out.exists():raise FileExistsError('Session --out must be fresh: '+str(out))
 if cache_root==out or out in cache_root.parents:
  raise ValueError('--cache must be outside the fresh Session --out directory')
 fixture_sha=sha256(state_path)
 session=Session(a.game,a.exe,out,world=False,benchmark=True)
 report=dict(identity=session.report,worlds=[],status='starting',
  selected_worlds=[world[0] for world in selected_worlds],
  warp_position_overrides=[] if ages else [dict(group=0,room=0xda,position=0x11,
   reason='Default center position enters an automatic warp; position 11 preserves native overworld room DA.')],
  fixture=dict(path=str(state_path),sha256=fixture_sha),rendering_version=RENDERING_VERSION,
  scope='native layout/graphics/OAM atlas, not a simultaneous full-world simulation or mechanics audit',
  cache=dict(root=str(cache_root),hits=0,captures=0,rejections=[]),
  reuse_policy='EXE changes permit cache reuse; each room retains its producing EXE SHA. Cached rooms do not validate the current EXE. Bump rendering version or use a separate cache after behavior changes.')
 entered=False
 try:
  with session as s:
   entered=True
   rom=s.rom.read_bytes();oam_bank=s.symbols['BASE_OAM_DATA_BANK']
   s.call('pause');s.call('load_state',path=str(state_path))
   prerequisites=dict(story_flags='unchanged from exact input fixture',
    fixture_global_flags_hex=s.peek('wGlobalFlags',16).hex(),
    fixture_companion=s.peek('wAnimalCompanion')[0],
    atlas_companion='fixture' if ages else 0x0b,
    seasons_natzu_modifier=None if ages else 1,
    seasonal_warp_preserve_bit=0x40,warp_transition=0x84,warp_position=0x55,
    source_fixed_tilesets='unchanged',world_hook=False,native_view=True,
    settle_initial_frames=64,settle_retry_frames=8,settle_retries=20,asset_scroll_modes=[0,1],
    rendering='native VRAM/metatiles/palettes/OAM; exclude Link and season-info overlay')
   contract=dict(game=game_id,rom_sha256=s.report['rom_sha256'],
    fixture_sha256=fixture_sha,rendering_version=RENDERING_VERSION,
    prerequisites=prerequisites,worlds=worlds)
   cache=RoomCache(cache_root,contract)
   report.update(prerequisites=prerequisites,status='running')
   report['cache'].update(key=cache.key,path=str(cache.path),contract=contract)
   save_json(s.out/'atlas.json',report)
   def step(n):
    s.call('step',count=n);deadline=time.monotonic()+30
    while not s.call('run_status')['paused']:
     if time.monotonic()>deadline:raise TimeoutError('native frame')
     time.sleep(.001)
   def read(addr,size,**bank):
    requests=[dict(cmd='peek',addr=f'{addr+i:04x}',len=min(256,size-i),**bank) for i in range(0,size,256)]
    return b''.join(bytes.fromhex(v['hex']) for v in s.batch(requests))
   for name,group,width,height,season in selected_worlds:
    atlas=Image.new('RGB',(width*160,height*128));rows=[];failures=[]
    path=s.out/(name+'.png')
    result=dict(name=name,file=str(path),dimensions=list(atlas.size),rooms=rows,
     failures=failures,complete=False,status='running',completed_rooms=0,completed_rows=0)
    report['worlds'].append(result)
    def checkpoint():
     result['completed_rooms']=len([row for row in rows if row.get('status')=='complete'])
     result['completed_rows']=result['completed_rooms']//width
     result['producer_exe_sha256s']=sorted({row['producer_exe_sha256'] for row in rows if row.get('status')=='complete'})
     save_png(path,atlas);save_json(s.out/'atlas.json',report)
    checkpoint()
    active_room=None
    try:
     for index,(x,y) in enumerate((x,y) for y in range(height) for x in range(width)):
      if a.sample and index>=a.sample:break
      room=y*16+x;active_room=room
      position=room_warp_position(ages,group,room)
      expected=1 if season is not None and room in natzu else season
      cached,rejection=cache.load(name,group,room,expected,position)
      if rejection:
       report['cache']['rejections'].append(dict(world=name,room=room,error=rejection))
       print(name,f'{room:02x}: cache rejected: {rejection}',flush=True)
      if cached:
       im,metadata=cached;row=dict(metadata['capture']);reused=True
       report['cache']['hits']+=1
      else:
       s.call('pause');s.call('load_state',path=str(state_path))
       s.call('oracle_world',reset=1,width=160,native=1)
       if not ages:s.poke('wAnimalCompanion',0x0b)
       if expected is not None:s.poke('wRoomStateModifier',expected)
       # bit6 preserves the explicitly selected season in native applyWarpDest_b04.
       s.poke('wWarpDestGroup',[0x80|group|(0x40 if season is not None else 0),room,0x84,position,1])
       step(64)
       for attempt in range(20):
        state=s.call('oracle_state');palette=s.peek('wPaletteThread_mode')[0]
        if state['group']==group and state['room']==room and not palette and state['transition']==2 and state['scroll'] in [0,1] and not s.peek('wWarpTransition2')[0]:break
        step(8)
       state=s.call('oracle_state')
       row=dict(room=room,group=state['group'],actual_room=state['room'],modifier=state['modifier'],warp_position=position,
        palette=s.peek('wPaletteThread_mode')[0],transition=state['transition'],
        scroll=state['scroll'],cutscene=state['cutscene'],text=state['text'],warp=s.peek('wWarpTransition2')[0])
       if (row['group']!=group or row['actual_room']!=room or row['palette'] or
           row['transition']!=2 or row['scroll'] not in [0,1] or row['warp'] or
           (expected is not None and row['modifier']!=expected)):
        raise RuntimeError('Native room did not settle: '+json.dumps(row))
       hardware=s.call('hw_state');ppu=s.call('ppu_state')
       data=(read(0x8000,8192,vram_bank=0)+read(0x8000,8192,vram_bank=1),
             read(0xd000,2048,wram_bank=3),read(s.symbols['wRoomLayout'],256),
             read(0xd000,4096,wram_bank=1),read(0xcb00,160),
             bytes.fromhex(hardware['bg_palette']),bytes.fromhex(hardware['obj_palette']),int(ppu['LCDC'],16))
       im=room_image(data,rom,oam_bank)
       metadata=cache.store(name,group,room,expected,im,row,s.report['exe_sha256'],s.out)
       report['cache']['captures']+=1;reused=False
      row.update(status='complete',cache_reused=reused,cache_key=cache.key,
       warp_position=metadata['capture'].get('warp_position',0x55),
       producer_exe_sha256=metadata['producer_exe_sha256'],
       producer_session_out=metadata['producer_session_out'],captured_utc=metadata['captured_utc'])
      atlas.paste(im,(x*160,y*128));rows.append(row)
      if index in [0,width*5+6]:
       save_png(s.out/f'{name}-{room:02x}-terrain.png',im)
       if not reused:s.call('screenshot',path=str(s.out/f'{name}-{room:02x}-native.png'))
      if (index+1)%width==0:
       checkpoint();print(name,f'{index+1}/{width*height}',flush=True)
      active_room=None
     result['complete']=len(rows)==width*height
     result['status']='complete' if result['complete'] else 'sample'
     checkpoint()
     print(name,'complete=',result['complete'],'failures=',len(failures),flush=True)
    except BaseException as error:
     failure=dict(room=active_room,group=group,status='failed',error_type=type(error).__name__,error=str(error))
     failures.append(failure);result['status']='failed';report['status']='failed'
     result['error']=failure;checkpoint()
     raise
   report['status']='complete' if all(world['complete'] for world in report['worlds']) else 'sample'
  if session.report.get('exit_code')!=0:
   raise RuntimeError('Native atlas session exited unsuccessfully: '+str(session.report.get('exit_code')))
 except BaseException as error:
  report.update(status='failed',error=dict(type=type(error).__name__,message=str(error)))
  raise
 finally:
  # Session.__exit__ updates this run's identity/strict-native exit evidence.
  if entered:save_json(session.out/'atlas.json',report)
 return report

def main():
 p=argparse.ArgumentParser(description=__doc__)
 for name in ['game','exe','out','state']:p.add_argument('--'+name,type=Path,required=True)
 p.add_argument('--sample',type=int,default=0)
 p.add_argument('--cache',type=Path,help='Stable per-room cache; default: <out parent>/<ages|seasons>-atlas-cache')
 p.add_argument('--world',action='append',metavar='NAME',help='Render only this title world; repeat to select several (default: all worlds)')
 a=p.parse_args()
 a.game=a.game.resolve()
 if a.sample<0:p.error('--sample must be nonnegative')
 try:select_worlds(title_worlds('Ages' in str(a.game)),a.world)
 except ValueError as error:p.error(str(error))
 render(a)

if __name__=='__main__':main()
