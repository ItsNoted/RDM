import http from 'node:http';
import fs from 'node:fs';
import {spawn} from 'node:child_process';
const socket = '/snapshot-ipc/capture.sock', max = 16 * 1024 * 1024;
const relay=process.env.SNAPSHOT_EGRESS;
if (!/^https?:\/\/\d+\.\d+\.\d+\.\d+:3128$/.test(relay || '')) throw Error('Missing fixed relay address');
let busy = false;
try { if(fs.lstatSync(socket).isSocket()) fs.unlinkSync(socket); } catch(e){if(e.code!=='ENOENT')throw e;}
const server=http.createServer({requestTimeout:5000,headersTimeout:4000},async (req,res)=>{
 const fail=(code)=>{res.writeHead(code,{'Content-Length':0});res.end()};
 if(req.method!=='POST'||req.url!=='/capture')return fail(404);
 if(busy)return fail(429);
 busy=true;
 try {
  const chunks=[];let n=0;
  for await(const chunk of req){n+=chunk.length;if(n>8192) return fail(413);chunks.push(chunk);}
  let url;
  try {url=new URL(Buffer.concat(chunks).toString('utf8'));} catch {return fail(400);}
  if(url.protocol!=='https:'||url.port||url.username||url.password||url.hostname.endsWith('.local')||!url.hostname.includes('.'))return fail(400);
  const options=JSON.stringify(['--proxy-server='+relay,'--proxy-bypass-list=<-loopback>','--disable-quic','--disable-background-networking']);
  const exe=fs.existsSync('/opt/single-file-cli/single-file-node.js')?'/opt/single-file-cli/single-file-node.js':null;
  if(!exe)return fail(503);
  const child=spawn('node',[exe,url.href,'--dump-content=true','--browser-executable-path=/usr/bin/chromium-browser','--compress-content=false','--compress-html=false','--self-extracting-archive=false','--block-scripts=true','--block-videos=true','--block-audios=true','--browser-wait-delay=800','--browser-load-max-time=22000','--browser-args='+options],{stdio:['ignore','pipe','ignore'],detached:true});
  const kill=()=>{try{process.kill(-child.pid,'SIGKILL')}catch{}};
  let size=0, data=[], over=false;
  const timeout=setTimeout(kill,40000);
  res.on('close',()=>{if(!res.writableEnded)kill()});
  child.stdout.on('data',x=>{size+=x.length;if(size>max){over=true;kill()}else data.push(x)});
  const code=await new Promise(resolve=>{child.on('error',()=>resolve(-1));child.on('close',resolve)});
  clearTimeout(timeout);
  if(over)return fail(413);
  if(code!==0||size<200)return fail(502);
  res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Content-Length':size});
  res.end(Buffer.concat(data,size));
 } catch { if(!res.headersSent)fail(502); } finally {busy=false;}
});
server.listen(socket,()=>fs.chmodSync(socket,0o660));
