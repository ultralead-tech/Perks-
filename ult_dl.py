#!/usr/bin/env python3
"""ULT-DL V2.2 - owner-controlled Termux media download manager.
Use only for media you own or are authorised to download.
"""
from __future__ import annotations
import json, os, re, shutil, signal, sqlite3, subprocess, sys, select, time, uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

APP = Path.home()/'.ult-dl'; CONFIG=APP/'config.json'; DB=APP/'history.sqlite3'
QUEUE=APP/'queue'; FAILED=APP/'failed'; LOGS=APP/'logs'; TMP=APP/'tmp'
VIDEO=Path.home()/'storage/Movies/work_video'; AUDIO=Path.home()/'storage/Movies/work_audio'
PRESETS={'best':2160,'high':1080,'medium':720,'low':480,'very-low':360}
AUDIO_FORMATS=('mp3','aac','m4a','opus','flac','wav','alac'); VIDEO_FORMATS=('mp4','mkv','webm')
DEFAULTS={'video_dir':str(VIDEO),'audio_dir':str(AUDIO),'last_dir':str(VIDEO),
 'video_format':'mp4','audio_format':'mp3','preset':'best','max_retries':3,'fragment_retries':5,
 'concurrent_fragments':2,'network_wait_seconds':60,'embed_metadata':True,
 'max_file_size_mb':1024,'speed_limit_kbps':0,'background_downloads':False,
 'auto_start_queue':False,'pause_on_network_change':True,'allow_downloads':True}

def now(): return datetime.now().astimezone().isoformat(timespec='seconds')
def redact(s):
 s=re.sub(r'https?://[^\s<>"\']+',lambda m:_safe_url(m.group()),str(s),flags=re.I)
 s=re.sub(r'(?i)\b(Bearer|Basic)\s+\S+',r'\1 [REDACTED]',s)
 s=re.sub(r'(?i)(authorization|cookie|set-cookie|x-api-key|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret|signature|sig)(\s*[:=]\s*)([^\s,;]+)',r'\1\2[REDACTED]',s)
 s=re.sub(r'\b[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b','[JWT REDACTED]',s)
 return re.sub(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b','[EMAIL REDACTED]',s)
def _safe_url(raw):
 trail=''
 while raw and raw[-1] in '.,);]': trail=raw[-1]+trail; raw=raw[:-1]
 try:
  p=urlsplit(raw); return f'{p.scheme}://{p.hostname or "[HOST]"}/[REDACTED]{trail}'
 except Exception: return '[URL REDACTED]'+trail
def say(s): print(redact(s),flush=True)
def cfg():
 try: return {**DEFAULTS,**json.loads(CONFIG.read_text())}
 except Exception: return DEFAULTS.copy()
def save_cfg(c): CONFIG.write_text(json.dumps(c,indent=2)+'\n'); CONFIG.chmod(0o600)
def valid_url(u):
 try: p=urlsplit(u.strip()); return p.scheme in ('http','https') and bool(p.hostname)
 except Exception: return False

def init():
 for p in (APP,QUEUE,FAILED,LOGS,TMP,Path(DEFAULTS['video_dir']),Path(DEFAULTS['audio_dir'])):
  p.mkdir(parents=True,exist_ok=True)
  try:p.chmod(0o700)
  except OSError:pass
 if not CONFIG.exists(): save_cfg(DEFAULTS.copy())
 with sqlite3.connect(DB) as con:
  con.execute('''CREATE TABLE IF NOT EXISTS downloads(
   id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, source_host TEXT, media_type TEXT NOT NULL,
   title TEXT, filepath TEXT, format TEXT, preset TEXT, status TEXT NOT NULL, exit_code INTEGER, bytes INTEGER)''')
  cols={r[1] for r in con.execute('PRAGMA table_info(downloads)')}
  additions={'url':'TEXT','quality':'TEXT','duration':'REAL','width':'INTEGER','height':'INTEGER','uploader':'TEXT',
   'extractor':'TEXT','thumbnail':'TEXT','codec':'TEXT','estimated_bytes':'INTEGER','destination':'TEXT','original_filename':'TEXT'}
  for name,typ in additions.items():
   if name not in cols: con.execute(f'ALTER TABLE downloads ADD COLUMN {name} {typ}')
  con.execute('CREATE INDEX IF NOT EXISTS idx_downloads_date ON downloads(created_at)')
  con.execute('CREATE INDEX IF NOT EXISTS idx_downloads_url ON downloads(url)')
 try: DB.chmod(0o600)
 except OSError:pass

def tools_ok():
 missing=[x for x in ('yt-dlp','ffmpeg') if not shutil.which(x)]
 if missing: say('Missing tools: '+', '.join(missing)+'; install yt-dlp and ffmpeg first.'); return False
 return True

def network_available():
 if not shutil.which('curl'): return True
 for host in ('https://www.google.com/generate_204','https://www.cloudflare.com/'):
  try:
   if subprocess.run(['curl','-fsSI','--connect-timeout','3','--max-time','5',host],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0:return True
  except Exception: pass
 return False

def network_help():
 say('No internet connection detected. Choose an action:')
 print('1 Open Internet settings\n2 Open mobile/SIM data settings\n3 Open Wi-Fi settings\n4 Check again\n5 Remind me later (15/30/60 min or tomorrow)\n0 Cancel')
 ch=input('Choice: ').strip()
 intents={'1':'android.settings.SETTINGS','2':'android.settings.DATA_USAGE_SETTINGS','3':'android.settings.WIFI_SETTINGS'}
 if ch in intents:
  if shutil.which('am'): subprocess.run(['am','start','-a',intents[ch]],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  else: say('Open Android Settings manually; Termux cannot switch mobile data/SIM for you.')
  return network_available()
 if ch=='4': return network_available()
 if ch=='5':
  print('1 15 minutes  2 30 minutes  3 1 hour  4 tomorrow  0 cancel')
  n=input('Reminder: ').strip(); mins={'1':15,'2':30,'3':60}.get(n)
  if n=='4': mins=24*60
  if mins:
   if shutil.which('termux-notification'):
    say(f'Reminder requested in {mins} minutes. Scheduling requires Termux:Boot/job-scheduler support; this build will not run hidden background work.')
    say('For now, set an Android Clock reminder; ULT-DL will check connection when reopened.')
   else: say('Set an Android Clock reminder; no background reminder service is installed.')
 return False

def metadata(url):
 # Metadata-only request; no media file is downloaded, but it uses network data.
 p=subprocess.run(['yt-dlp','--dump-single-json','--skip-download','--no-warnings',url],capture_output=True,text=True,timeout=90)
 if p.returncode: return None
 try:return json.loads(p.stdout)
 except Exception:return None

def size_guess(info,mode):
 if not info:return None
 if mode=='audio':
  for k in ('filesize','filesize_approx'):
   if info.get(k):return int(info[k])
  dur=info.get('duration'); abr=info.get('abr')
  if dur and abr:return int(float(dur)*float(abr)*1000/8)
 else:
  for k in ('filesize','filesize_approx'):
   if info.get(k):return int(info[k])
  formats=info.get('formats') or []
  h=info.get('_ult_height')
  candidates=[f for f in formats if f.get('vcodec')!='none' and (not h or (f.get('height') or 0)<=h)]
  if candidates:
   f=max(candidates,key=lambda x:(x.get('height') or 0,x.get('tbr') or 0))
   if f.get('filesize') or f.get('filesize_approx'):return int(f.get('filesize') or f.get('filesize_approx'))
   if info.get('duration') and f.get('tbr'):return int(float(info['duration'])*float(f['tbr'])*1000/8)
 return None

def fmt_size(n):
 if n is None:return 'unknown'
 x=float(n)
 for u in ('B','KB','MB','GB','TB'):
  if x<1024:return f'{x:.1f} {u}'
  x/=1024
 return f'{x:.1f} PB'
def quality_label(mode,preset,height,fmt): return (f'{height or PRESETS.get(preset,2160)}p {fmt}' if mode=='video' else f'{fmt} / {preset}')
def record(url,mode,fmt,preset,status,code=None,path=None,info=None,quality=None,estimate=None,dest=None):
 info=info or {}; p=urlsplit(url) if valid_url(url) else None
 try:size=Path(path).stat().st_size if path and Path(path).is_file() else None
 except OSError:size=None
 with sqlite3.connect(DB) as con:
  con.execute('''INSERT INTO downloads(created_at,source_host,media_type,title,filepath,format,preset,status,exit_code,bytes,
   url,quality,duration,width,height,uploader,extractor,thumbnail,codec,estimated_bytes,destination,original_filename)
   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
   (now(),p.hostname if p else None,mode,info.get('title'),str(path) if path else None,fmt,preset,status,code,size,url,quality,
    info.get('duration'),info.get('width'),info.get('height'),info.get('uploader') or info.get('channel'),info.get('extractor_key') or info.get('extractor'),
    info.get('thumbnail'),info.get('vcodec'),estimate,str(dest or ''),Path(path).name if path else None))

def duplicates(url,quality):
 with sqlite3.connect(DB) as con:
  rows=con.execute('SELECT id,created_at,title,filepath,bytes,status,quality,destination FROM downloads WHERE url=? ORDER BY id DESC LIMIT 10',(url,)).fetchall()
 if not rows:return False
 print('\nMATCHING DOWNLOAD HISTORY (URL kept private; not displayed)')
 for i,r in enumerate(rows,1):
  exists=bool(r[3] and Path(r[3]).is_file())
  print(f'{i}. {r[1]} | {r[2] or "Untitled"} | {r[6] or "quality unknown"} | {fmt_size(r[4])} | {"file exists" if exists else "file missing/moved"}')
  if r[3]:print('   '+r[3])
 print('1 Download again  2 Cancel')
 return input('Choice: ').strip()!='1'

def choose_destination(mode):
 c=cfg(); default=c['video_dir'] if mode=='video' else c['audio_dir']
 print(f'\nDestination default: {default}\n1 Use default\n2 Use last-used destination\n3 Enter one-time/permanent destination')
 ch=input('Choice [1]: ').strip() or '1'
 if ch=='2': dest=Path(c.get('last_dir') or default).expanduser()
 elif ch=='3':
  raw=input('Destination path: ').strip().strip('"')
  if not raw:return Path(default)
  dest=Path(raw).expanduser()
  if not dest.is_absolute():dest=(Path.cwd()/dest).resolve()
  perm=input('Save as default for this media type? [y/N]: ').strip().lower()=='y'
  if perm:c['video_dir' if mode=='video' else 'audio_dir']=str(dest);save_cfg(c)
 else:dest=Path(default).expanduser()
 try:dest.mkdir(parents=True,exist_ok=True)
 except OSError as e:say(f'Cannot use destination: {e}');return Path(default)
 c['last_dir']=str(dest);save_cfg(c);return dest

def quality_args(mode,preset,height,bitrate,fmt):
 c=cfg()
 if mode=='video':
  h=height or PRESETS.get(preset,2160)
  form='bv*+ba/b' if h>=2160 else f'bv*[height<={h}]+ba/b[height<={h}]'
  return ['-f',form,'--merge-output-format',fmt or c['video_format']]
 fmt=(fmt or c['audio_format']).lower(); a=['-x','--audio-format',fmt]
 if fmt in ('mp3','aac','m4a','opus'):a+=['--audio-quality',bitrate or '5']
 return a

def progress_line(line):
 if not line.startswith('ULT_PROGRESS:'):return False
 parts=line.strip().split(':',1)[1].split('|')
 try:
  got=int(parts[0]) if parts[0].isdigit() else 0; total=int(parts[1]) if len(parts)>1 and parts[1].isdigit() else 0
  speed=float(parts[2]) if len(parts)>2 and parts[2] not in ('NA','None','') else 0
  eta=parts[3] if len(parts)>3 else '?'; pct=parts[4] if len(parts)>4 else ''
  barpct=min(100,int(got*100/total)) if total else 0; bar='█'*(barpct//5)+'░'*(20-barpct//5)
  print(f'\r[{bar}] {pct or (str(barpct)+"%" if total else "size unknown")}  {fmt_size(got)} / {fmt_size(total or None)}  {fmt_size(speed)+"/s" if speed else "speed ?"}  ETA {eta}      ',end='',flush=True)
  return got
 except Exception:return False

def stop_proc(proc,delete=False,tmpdir=None):
 try:proc.send_signal(signal.SIGCONT)
 except Exception:pass
 try:proc.send_signal(signal.SIGINT); proc.wait(timeout=12)
 except Exception:
  try:proc.terminate();proc.wait(timeout=5)
  except Exception:proc.kill()
 if delete and tmpdir:shutil.rmtree(tmpdir,ignore_errors=True)

def run_download(url,mode,preset='best',height=None,bitrate=None,fmt=None):
 c=cfg()
 if not c.get('allow_downloads',True):say('Downloads are disabled in Owner Controls.');return False
 if not valid_url(url):say('Invalid URL.');return False
 if not tools_ok():return False
 if not network_available() and not network_help():say('Still offline. No download started.');return False
 if not c.get('background_downloads',False):say('Foreground-only mode: download runs only while this screen remains active.')
 fmt=fmt or (c['video_format'] if mode=='video' else c['audio_format'])
 q=quality_label(mode,preset,height,fmt)
 if duplicates(url,q):say('Download cancelled; no network transfer started.');return False
 # Metadata request is explicitly shown as a network operation.
 print('\nChecking media metadata (small network request; no media download yet)...')
 info=metadata(url) or {}; title=info.get('title') or 'Unknown title'
 if mode=='video':info['_ult_height']=height or PRESETS.get(preset,2160)
 estimate=size_guess(info,mode); threshold=max(1,int(c.get('max_file_size_mb',1024)))*1024*1024
 print(f'Title: {title}\nQuality: {q}\nEstimated size: {fmt_size(estimate)} (estimate, not guarantee)\nMaximum-file-size decision point: {fmt_size(threshold)}')
 if estimate and estimate>threshold:
  print('Estimate exceeds your configured limit. 1 Continue  2 Cancel  3 Change limit')
  a=input('Choice: ').strip()
  if a=='3':
   try:c['max_file_size_mb']=max(1,int(input('New maximum size in MB: ')));save_cfg(c);threshold=c['max_file_size_mb']*1024*1024
   except ValueError:say('Invalid limit.');return False
  elif a!='1':say('Cancelled before media download.');return False
 dest=choose_destination(mode); jobid=uuid.uuid4().hex[:10]; tmpdir=TMP/jobid;tmpdir.mkdir(parents=True,exist_ok=True)
 args=['yt-dlp','--newline','--progress','--progress-template','download:ULT_PROGRESS:%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.speed)s|%(progress.eta)s|%(progress._percent_str)s',
  '--continue','--no-overwrites','--no-playlist','--retries',str(c['max_retries']),'--fragment-retries',str(c['fragment_retries']),
  '--extractor-retries','3','--file-access-retries','5','--socket-timeout','30','--concurrent-fragments',str(c['concurrent_fragments']),
  '--retry-sleep','http:exp=1:20','--retry-sleep','fragment:exp=1:20','--js-runtimes','node','-o','%(title).180B [%(id)s].%(ext)s',
  '-P',str(dest),'--paths',f'temp:{tmpdir}','--download-archive',str(APP/f'{mode}-archive.txt'),'--print','after_move:ULT_PATH:%(filepath)s','--print','before_dl:ULT_TITLE:%(title)s']
 if c.get('embed_metadata',True):args.append('--embed-metadata')
 if int(c.get('speed_limit_kbps',0))>0:args+=['-r',f'{int(c["speed_limit_kbps"])}K']
 args+=quality_args(mode,preset,height,bitrate,fmt);args.append(url)
 log=LOGS/f'run-{datetime.now().strftime("%Y%m%d-%H%M%S")}-{jobid}.log';final=None;bytes_seen=0;size_limit_hit=False
 print(f'\nACTIVE DOWNLOAD URL (visible only on this screen): {url}')
 print('Controls: type p + Enter to pause/resume; s + Enter to stop and keep partial. Ctrl+C also stops.')
 say('Starting...')
 try:
  proc=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace',bufsize=1)
  paused=False
  with log.open('a',encoding='utf-8') as lf:
   while True:
    ready,_,_=select.select([proc.stdout,sys.stdin],[],[],0.25)
    if proc.stdout in ready:
     line=proc.stdout.readline()
     if not line and proc.poll() is not None: break
     line=line.rstrip('\n')
     if line.startswith('ULT_PATH:'):final=line.split(':',1)[1].strip();continue
     if line.startswith('ULT_TITLE:'):continue
     n=progress_line(line)
     if isinstance(n,int) and n>bytes_seen:bytes_seen=n
     safe=redact(line)
     if not line.startswith('ULT_PROGRESS:') and safe.strip():
      print('\n'+safe,flush=True);lf.write(safe+'\n')
    if sys.stdin in ready:
     cmd=sys.stdin.readline().strip().lower()
     if cmd=='p':
      if paused:proc.send_signal(signal.SIGCONT);paused=False;say('Resumed.')
      else:proc.send_signal(signal.SIGSTOP);paused=True;say('Paused. Type p then Enter to resume.')
     elif cmd=='s':say('Stopping; partial data will be retained.');stop_proc(proc);break
    if bytes_seen>=threshold and not size_limit_hit:
     size_limit_hit=True;print('\n\nMAXIMUM FILE-SIZE DECISION POINT REACHED.')
     proc.send_signal(signal.SIGSTOP)
     print('1 Continue  2 Stop and retain partial  3 Stop and delete incomplete temp data  4 Restart at lower quality  5 Change limit')
     choice=input('Choice: ').strip()
     if choice=='1':proc.send_signal(signal.SIGCONT)
     elif choice in ('2','3'):
      stop_proc(proc,choice=='3',tmpdir);final=None;break
     elif choice=='4':
      stop_proc(proc,False,tmpdir);say('Stopped. Re-run and choose a lower quality; partial data is retained where compatible.');final=None;break
     elif choice=='5':
      try:c['max_file_size_mb']=max(1,int(input('New limit MB: ')));save_cfg(c);threshold=c['max_file_size_mb']*1024*1024;proc.send_signal(signal.SIGCONT)
      except ValueError:say('Invalid limit; stopping and retaining partial.');stop_proc(proc);break
     else: say('Invalid choice; stopping and retaining partial.');stop_proc(proc);break
    if proc.poll() is not None and not ready: break
  code=proc.wait()
 except KeyboardInterrupt:
  try:stop_proc(proc)
  except Exception:pass
  code=130;say('\nStopped by owner; partial data retained where supported.')
 except Exception as e:
  code=70;say(f'Execution error: {e}')
 print('')
 if code==0 and final:
  record(url,mode,fmt,preset,'completed',code,final,info,q,estimate,dest)
  try:shutil.rmtree(tmpdir,ignore_errors=True)
  except Exception:pass
  p=Path(final);say('DOWNLOAD COMPLETE')
  print(f'Filename: {p.name}\nActual size: {fmt_size(p.stat().st_size if p.exists() else None)}\nQuality: {q}\nDestination: {p}')
  print('1 Open file  2 Open folder  3 Copy path  0 Return')
  a=input('Action: ').strip()
  if a=='1' and shutil.which('termux-open'):subprocess.run(['termux-open',str(p)])
  elif a=='2' and shutil.which('termux-open'):subprocess.run(['termux-open',str(dest)])
  elif a=='3':
   if shutil.which('termux-clipboard-set'):subprocess.run(['termux-clipboard-set',str(p)])
   else:print(str(p))
  return True
 status='cancelled' if code==130 else ('stopped_at_limit' if size_limit_hit else 'failed')
 record(url,mode,fmt,preset,status,code,final,info,q,estimate,dest)
 if status in ('failed','cancelled','stopped_at_limit'):
  fp=FAILED/f'{mode}s.txt';fp.parent.mkdir(parents=True,exist_ok=True)
  with fp.open('a',encoding='utf-8') as f:f.write(url+'\n')
  fp.chmod(0o600)
 say(f'Download ended: {status}; partial files are retained unless you selected deletion.')
 return False

def ask_quality(mode):
 print('1 Best  2 High  3 Medium  4 Low  5 Very Low  6 Custom')
 ch=input('Quality: ').strip(); names={'1':'best','2':'high','3':'medium','4':'low','5':'very-low'}
 if ch in names:return names[ch],None,None,None
 if ch!='6':return 'best',None,None,None
 if mode=='video':
  try:h=int(input('Maximum height (240/360/480/720/1080/1440/2160): '))
  except ValueError:h=1080
  h=min((240,360,480,720,1080,1440,2160),key=lambda x:abs(x-h)); f=input('Container mp4/mkv/webm [mp4]: ').strip().lower() or 'mp4'
  return 'custom',h,None,f if f in VIDEO_FORMATS else 'mp4'
 f=input('Audio format mp3/aac/m4a/opus/flac/wav/alac [mp3]: ').strip().lower() or 'mp3';f=f if f in AUDIO_FORMATS else 'mp3'
 b=input('Audio quality (0 best, 64K/96K/128K/192K/256K/320K) [5]: ').strip() or '5' if f in ('mp3','aac','m4a','opus') else None
 return 'custom',None,b,f

def download_prompt(mode):
 url=input('Paste media URL: ').strip();preset,h,b,f=ask_quality(mode);run_download(url,mode,preset,h,b,f)
def batch(mode):
 path=QUEUE/f'{mode}s.txt';path.touch(mode=0o600,exist_ok=True);urls=[x.strip() for x in path.read_text().splitlines() if x.strip() and not x.lstrip().startswith('#')]
 if not urls:say(f'Queue is empty: {path}');return
 ok=0
 for i,u in enumerate(urls,1):say(f'Queue item {i}/{len(urls)}');ok+=bool(run_download(u,mode))
 say(f'Batch result: {ok}/{len(urls)} successful; {len(urls)-ok} failed.')
def retry_failed(mode):
 fp=FAILED/f'{mode}s.txt'
 if not fp.exists() or not fp.stat().st_size:say('No failed URLs recorded.');return
 urls=list(dict.fromkeys(x.strip() for x in fp.read_text().splitlines() if x.strip()))
 remaining=[]
 for i,u in enumerate(urls,1):
  say(f'Retrying failed item {i}/{len(urls)}')
  if not run_download(u,mode):remaining.append(u)
 tmp=fp.with_suffix('.tmp');tmp.write_text(''.join(u+'\n' for u in remaining));tmp.chmod(0o600);tmp.replace(fp)
 say(f'Retry pass complete: {len(remaining)} still unsuccessful.')

def history():
 with sqlite3.connect(DB) as con: rows=con.execute('SELECT created_at,media_type,title,status,quality,bytes,filepath,url FROM downloads ORDER BY id DESC LIMIT 30').fetchall()
 if not rows:say('No history yet.');return
 for r in rows:
  print(f'\n{r[0]} | {r[1]} | {r[3]} | {r[4] or "-"} | {fmt_size(r[5])}\n{r[2] or "Untitled"}\n{r[6] or "No final path"} | {"file exists" if r[6] and Path(r[6]).is_file() else "file missing/moved"}')
 print('\nOriginal URLs are stored privately for duplicate detection and are not displayed in this view.')
def file_manager():
 c=cfg()
 for key in ('video_dir','audio_dir'):
  d=Path(c[key]).expanduser();print(f'\n{d}')
  if not d.exists():continue
  for p in sorted((x for x in d.iterdir() if x.is_file()),key=lambda x:x.stat().st_mtime,reverse=True)[:30]:print(f'{p.name} ({fmt_size(p.stat().st_size)})')
def settings():
 c=cfg();print(json.dumps(c,indent=2));print('\n1 Toggle downloads  2 Max file size MB  3 Speed cap KB/s (0 unlimited)  4 Video destination  5 Audio destination  6 Background downloads  7 Auto-start queue  8 Pause on network change  0 Back')
 ch=input('Choice: ').strip()
 if ch=='1':c['allow_downloads']=not c['allow_downloads']
 elif ch in ('2','3'):
  try:c['max_file_size_mb' if ch=='2' else 'speed_limit_kbps']=max(0,int(input('New value: ')))
  except ValueError:say('Enter a whole number.');return
 elif ch in ('4','5'):
  v=input('New path: ').strip().strip('"')
  if v:
   p=Path(v).expanduser();p.mkdir(parents=True,exist_ok=True);c['video_dir' if ch=='4' else 'audio_dir']=str(p)
 elif ch=='6':c['background_downloads']=not c['background_downloads'];say('Note: Termux build still runs in foreground; background service is not implemented.')
 elif ch=='7':c['auto_start_queue']=not c['auto_start_queue']
 elif ch=='8':c['pause_on_network_change']=not c['pause_on_network_change'];say('Network-change monitoring is best-effort; native Android integration is deferred.')
 else:return
 save_cfg(c);say('Settings saved.')
def convert():
 if not shutil.which('ffmpeg'):say('Install ffmpeg first.');return
 src=Path(input('Input file: ').strip().strip('"')).expanduser()
 if not src.is_file():say('File not found.');return
 ext=input('Output extension: ').strip().lower().lstrip('.')
 if ext not in AUDIO_FORMATS+VIDEO_FORMATS:say('Unsupported format.');return
 out=src.with_suffix('.'+ext)
 if out.exists() and input('Overwrite? [y/N] ').lower()!='y':return
 r=subprocess.run(['ffmpeg','-hide_banner','-i',str(src),'-y',str(out)])
 say('Conversion complete.' if r.returncode==0 else 'Conversion failed.')
def main():
 init()
 while True:
  print('''\n==================================================\n ULT-DL V2.2 | ULTRALEAD & UMAKER\n Owner-controlled Termux media manager\n==================================================\n1 Download video\n2 Download audio\n3 Batch videos\n4 Batch audio\n5 Retry failed videos\n6 Retry failed audio\n7 Download history / media library\n8 Media converter\n9 File manager\n10 Owner controls / settings\n11 Quality guide\n0 Exit\n--------------------------------------------------''')
  ch=input('Select option: ').strip()
  if ch=='1':download_prompt('video')
  elif ch=='2':download_prompt('audio')
  elif ch=='3':batch('video')
  elif ch=='4':batch('audio')
  elif ch=='5':retry_failed('video')
  elif ch=='6':retry_failed('audio')
  elif ch=='7':history()
  elif ch=='8':convert()
  elif ch=='9':file_manager()
  elif ch=='10':settings()
  elif ch=='11':print('Best=up to 2160p; High=1080p; Medium=720p; Low=480p; Very Low=360p. Actual availability depends on source. Estimated size is not guaranteed. Lossless formats cannot restore source quality.')
  elif ch=='0':say('ULT-DL closed.');break
  else:say('Invalid selection.')
  input('\nPress Enter to return to menu...')
if __name__=='__main__':
 try:main()
 except (EOFError,KeyboardInterrupt):print('\nULT-DL closed.')
