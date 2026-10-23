"""Build attributed, reproducible video comparison pairs from downloaded films.

Usage: python scripts/build-video-comparison-examples.py --cache PATH --ffmpeg PATH
The cache contains sources.json and its downloaded media; runtime needs neither
FFmpeg nor the full films. Each output recipe and both input hashes are recorded.
"""
from pathlib import Path
import argparse,hashlib,json,shutil,subprocess
from datetime import datetime,timezone
import cv2

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument('--cache',type=Path,required=True)
parser.add_argument('--ffmpeg',type=Path,required=True)
parser.add_argument('--font',type=Path,default=Path('C:/Windows/Fonts/simkai.ttf'))
parser.add_argument('--reuse',action='store_true')
args=parser.parse_args();CACHE=args.cache.resolve();FFMPEG=args.ffmpeg.resolve()
OUT=ROOT/'frontend/public/video-comparison-examples';OUT.mkdir(parents=True,exist_ok=True)
for name in ['media','posters','sources']:(OUT/name).mkdir(exist_ok=True)
sources=json.loads((CACHE/'sources.json').read_text(encoding='utf-8'))
for item in sources:
 source_path=(CACHE/item['media_file']).resolve()
 if not source_path.is_relative_to(CACHE):raise ValueError('Source escapes cache')
 with source_path.open('rb') as stream:
  if hashlib.file_digest(stream,'sha256').hexdigest()!=item['media_sha256']:raise ValueError('Source integrity check failed')
by_source={item['id']:item for item in sources}
shutil.copyfile(args.font,CACHE/'comparison-font.ttf')
assets={};cases=[]
previous={item['id']:item for item in json.loads((OUT/'manifest.json').read_text(encoding='utf-8'))['assets']} if args.reuse and (OUT/'manifest.json').is_file() else {}

def reusable(ident,recipe):
 item=previous.get(ident);path=OUT/'media'/f'{ident}.mp4'
 return bool(item and item['recipe']==recipe and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==item['sha256'])

def run(command):
 result=subprocess.run([str(FFMPEG),'-hide_banner','-loglevel','error','-y',*command],cwd=CACHE,capture_output=True)
 if result.returncode:raise RuntimeError(result.stderr.decode('utf-8',errors='replace'))

ENCODE=['-an','-c:v','libx264','-preset','fast','-crf','21','-pix_fmt','yuv420p','-threads','2','-movflags','+faststart']
def register(ident,title,path,source_ids,recipe,pattern):
 cap=cv2.VideoCapture(str(path));duration=cap.get(cv2.CAP_PROP_FRAME_COUNT)/cap.get(cv2.CAP_PROP_FPS)
 width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH));height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT));cap.release()
 if not .1<duration<60:raise ValueError((ident,duration))
 poster=OUT/'posters'/f'{ident}.jpg'
 run(['-ss',str(min(2.5,duration/3)),'-i',str(path),'-frames:v','1','-vf','scale=480:270:force_original_aspect_ratio=decrease,pad=480:270:(ow-iw)/2:(oh-ih)/2','-threads','2',str(poster)])
 item={'id':ident,'title':title,'filename':title+'.mp4','path':'/video-comparison-examples/media/'+path.name,
  'poster':'/video-comparison-examples/posters/'+poster.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
  'poster_sha256':hashlib.sha256(poster.read_bytes()).hexdigest(),'bytes':path.stat().st_size,
  'duration':round(duration,3),'width':width,'height':height,'source_ids':source_ids,'recipe':recipe,'pattern':pattern}
 assets[ident]=item;return ident

def clip(ident,film,start,duration,title):
 source=by_source[film];path=OUT/'media'/f'{ident}.mp4'
 recipe={'operation':'source_excerpt','film_start':start,'duration':duration,'audio':'removed','normalize':'640x360, 24 fps, H.264; preserve aspect ratio'}
 if not reusable(ident,recipe):run(['-ss',str(start),'-i',str(CACHE/source['media_file']),'-t',str(duration),'-vf','scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24',*ENCODE,str(path)])
 return register(ident,title,path,[film],recipe,'原片片段')

def transform(ident,parent,title,filters,pattern):
 source=assets[parent];path=OUT/'media'/f'{ident}.mp4'
 input_path=OUT/'media'/Path(source['path']).name
 complex_filter='[' in filters
 recipe={'operation':'transform','parent':parent,'filter':filters,'parent_sha256':source['sha256']}
 if not reusable(ident,recipe):run(['-i',str(input_path),'-filter_complex' if complex_filter else '-vf',filters,*ENCODE,str(path)])
 return register(ident,title,path,source['source_ids'],recipe,pattern)

def splice(ident,segments,title,pattern):
 parents=list(dict.fromkeys(parent for parent,_,_ in segments));path=OUT/'media'/f'{ident}.mp4'
 inputs=[];filters=[];labels=[];origin=[]
 for index,(parent,start,end) in enumerate(segments):
  inputs+=['-ss',str(start),'-t',str(end-start),'-i',str(OUT/'media'/Path(assets[parent]['path']).name)]
  filters.append(f'[{index}:v]setpts=PTS-STARTPTS,setsar=1[v{index}]');labels.append(f'[v{index}]')
  origin.append({'parent':parent,'start':start,'end':end,'sha256':assets[parent]['sha256']})
 filters.append(''.join(labels)+f'concat=n={len(segments)}:v=1:a=0[out]')
 recipe={'operation':'splice','segments':origin}
 if not reusable(ident,recipe):run([*inputs,'-filter_complex',';'.join(filters),'-map','[out]',*ENCODE,str(path)])
 source_ids=list(dict.fromkeys(film for parent in parents for film in assets[parent]['source_ids']))
 return register(ident,title,path,source_ids,recipe,pattern)

def case(ident,title,category,source,targets,tags):
 cases.append({'id':ident,'title':title,'category':category,'source_id':source,'target_ids':targets,'tags':tags})
 print(ident,len(targets),flush=True)

steel=clip('steel-actors','steel',0,18,'真人剧情_参考片段')
hero=clip('sintel-hero','sintel',20,18,'人物动画_参考片段')
bunny=clip('bunny-close','bunny',108,18,'森林角色_参考片段')
story=clip('bunny-story','bunny',138,24,'森林故事_参考片段')
dream=clip('dream-machinery','dream',26,18,'机械场景_参考片段')
caption="drawbox=x=0:y=ih-58:w=iw:h=58:color=black@0.68:t=fill,drawtext=fontfile=comparison-font.ttf:text='换个视角，再看这段故事':fontcolor=white:fontsize=22:x=(w-text_w)/2:y=h-43"
watermark="drawbox=x=iw-155:y=10:w=145:h=36:color=black@0.5:t=fill,drawtext=fontfile=comparison-font.ttf:text='片段重剪':fontcolor=white:fontsize=20:x=w-138:y=17"
case('actor-mirror','真人镜像与裁切','真人剧情',steel,[
 transform('actor-flip',steel,'真人剧情_水平镜像','hflip','水平镜像'),
 transform('actor-crop',steel,'真人剧情_镜像裁切','crop=iw*0.82:ih*0.82,hflip,scale=640:360','镜像 + 中心裁切'),
 transform('actor-grade',steel,'真人剧情_镜像调色','hflip,eq=contrast=1.08:brightness=0.025:saturation=0.75','镜像 + 调色')],['镜像','裁切','调色'])
case('hero-captions','字幕遮挡与加水印','人物动画',hero,[
 transform('hero-caption',hero,'人物动画_字幕版',caption,'底部字幕'),
 transform('hero-watermark',hero,'人物动画_水印版',watermark,'角落水印'),
 transform('hero-caption-flip',hero,'人物动画_镜像字幕','hflip,'+caption+','+watermark,'镜像 + 字幕 + 水印')],['字幕','水印','镜像'])
case('animation-speed','动画加速与慢放','角色动画',bunny,[
 transform('bunny-fast',bunny,'森林角色_加速版','setpts=PTS/1.25,fps=24','1.25 倍速'),
 transform('bunny-slow',bunny,'森林角色_慢速版','setpts=PTS/0.8,fps=24','0.8 倍速')],['加速','慢放','时间对应'])
case('scene-reorder','片段重排与拼接','角色动画',story,[
 splice('story-reorder',[(story,12,18),(story,0,6),(story,6,12)],'森林故事_重新排序','三段顺序重排'),
 splice('story-excerpt',[(story,2,7),(story,16,22)],'森林故事_跳剪摘录','两段间隔摘录'),
 transform('story-reorder-flip','story-reorder','森林故事_重排镜像','hflip','重排 + 镜像')],['重排','跳剪','镜像'])
case('scene-overlay','场景裁切与边框','机械场景',dream,[
 transform('dream-crop',dream,'机械场景_中心放大','crop=iw*0.75:ih*0.75,scale=640:360','中心放大'),
 transform('dream-framed',dream,'机械场景_外框包装','scale=576:324,pad=640:360:32:18:color=0x142c22','加边框 + 缩放')],['裁切','放大','边框'])
case('partial-overlap','混入其他作品画面','混合剪辑',steel,[
 splice('mixed-two-thirds',[(steel,0,6),(bunny,0,6),(steel,12,18)],'混剪_两段原片','两段原片 + 中间其他作品'),
 splice('mixed-half',[(bunny,6,12),(steel,3,9)],'混剪_部分原片','其他作品 + 一段原片'),
 transform('mixed-flip','mixed-two-thirds','混剪_镜像包装','hflip,'+watermark,'混剪 + 镜像 + 水印')],['混剪','部分重合','定位'])
case('unrelated-films','不同作品对照','对照材料',steel,[hero,bunny,dream],['不同作品','同场比对'])
case('repeated-excerpts','同一片段重复使用','人物动画',hero,[
 splice('hero-repeat',[(hero,2,6),(hero,2,6)],'人物动画_重复片段','同一原片片段重复两次'),
 splice('hero-repeat-reorder',[(hero,12,17),(hero,12,17),(hero,2,6)],'人物动画_重复重排','重复 + 重新排列'),
 splice('hero-jump-repeat',[(hero,0,4),(hero,8,12),(hero,0,4)],'人物动画_跳剪重复','间隔摘录 + 重复')],['重复','摘录','定位'])
cases.sort(key=lambda item:item['id']=='unrelated-films')
used={ident for item in cases for ident in [item['source_id'],*item['target_ids']]}
assets={ident:item for ident,item in assets.items() if ident in used}

for item in sources:
 snapshot=CACHE/(item['id']+'-license.html');shutil.copyfile(snapshot,OUT/'sources'/snapshot.name)
 item['license_snapshot']='/video-comparison-examples/sources/'+snapshot.name
 # The large full films remain outside the deployable runtime.
 item.pop('media_file',None)
manifest={'version':'2026-10-14','created_at':datetime.now(timezone.utc).isoformat(),'sources':sources,'assets':list(assets.values()),'cases':cases,
 'construction':'Authorized public-film excerpts and controlled edits; not recordings of actual infringement or AI-generated remixes.',
 'execution':'Examples supply files only. Every displayed result is computed by the comparison backend.',
 'encoding':subprocess.check_output([str(FFMPEG),'-version'],text=True).splitlines()[0]}
(OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
(ROOT/'frontend/lib/video-comparison-examples.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
lines=['# 视频二创比对素材来源','','所有对照版本由公开影片片段经过所列操作生成，属于可复现的编辑对照，不代表实际侵权事件或实际 AI 生成。模型推理不读取改动标签、脚本或预期结果。','',
 '音轨未纳入样例。原片完整下载来源、哈希、片段起止、改动配方和样例哈希见 manifest.json。','']
for item in sources:lines += [f"## {item['title']}",'',item['credit'],item['license'],f"影片下载：{item['url']}",f"授权来源：{item['license_url']}",'']
lines += ['## 本轮编辑操作','','截取、镜像、裁切、字幕、水印、调速、调色、边框、片段重排、重复与混剪。保留版权归属，所有衍生片段应与上述来源、许可和改动说明一同提供。','',
 'Sintel 完整预告片（含署名画面）可从其原始下载链接取得。公开展示与分发时保留本文件、许可链接和原片署名信息。']
(OUT/'来源与改动记录.md').write_text('\n'.join(lines),encoding='utf-8')
print(json.dumps({'cases':len(cases),'assets':len(assets),'bytes':sum(item['bytes'] for item in assets.values())}))
