/* ===== núcleo de cálculo (sin DOM) ===== */
const RAD=Math.PI/180;
function parseDXF(txt){
  const L=txt.split(/\r?\n/);if(L.length<4)throw new Error('Archivo vacío.');
  if(txt.slice(0,22).includes('AutoCAD Binary DXF'))throw new Error('DXF binario: guárdelo como DXF ASCII.');
  const ents=[];let i=0,inEnt=false,cur=null;
  while(i<L.length-1){
    const code=parseInt(L[i],10),val=(L[i+1]||'').trim();i+=2;
    if(code===0){
      if(val==='SECTION'){continue;}
      if(cur)ents.push(cur);cur=null;
      if(val==='ENDSEC'){inEnt=false;continue;}
      if(inEnt)cur={t:val,layer:'0',g:[]};
      continue;}
    if(code===2&&!cur&&val==='ENTITIES'){inEnt=true;continue;}
    if(cur){if(code===8)cur.layer=val;cur.g.push(code,parseFloat(val));}
  }
  if(cur)ents.push(cur);
  // agrupar POLYLINE + VERTEX
  const polys=[];let pl=null;
  const grab=(g,c)=>{const o=[];for(let k=0;k<g.length;k+=2)if(g[k]===c)o.push(g[k+1]);return o;};
  for(const e of ents){
    if(e.t==='POLYLINE'){pl={layer:e.layer,elev:(grab(e.g,30)[0])||0,flag:(grab(e.g,70)[0])||0,v:[]};continue;}
    if(e.t==='VERTEX'&&pl){const x=grab(e.g,10)[0],y=grab(e.g,20)[0],z=grab(e.g,30)[0]||0;const f=grab(e.g,70)[0]||0;
      if(!(f&128&&!(f&64)))pl.v.push([x,y,(pl.flag&8||pl.flag&16||pl.flag&64)?z:pl.elev]);continue;}
    if(e.t==='SEQEND'&&pl){polys.push({layer:pl.layer,p:pl.v,closed:pl.flag&1});pl=null;continue;}
    if(e.t==='LWPOLYLINE'){const xs=grab(e.g,10),ys=grab(e.g,20),z=grab(e.g,38)[0]||0;polys.push({layer:e.layer,p:xs.map((x,k)=>[x,ys[k],z]),closed:(grab(e.g,70)[0]||0)&1});}
    else if(e.t==='LINE'){polys.push({layer:e.layer,p:[[grab(e.g,10)[0],grab(e.g,20)[0],grab(e.g,30)[0]||0],[grab(e.g,11)[0],grab(e.g,21)[0],grab(e.g,31)[0]||0]]});}
    else if(e.t==='POINT'){polys.push({layer:e.layer,p:[[grab(e.g,10)[0],grab(e.g,20)[0],grab(e.g,30)[0]||0]]});}
    else if(e.t==='3DFACE'){const p=[];for(let k=0;k<4;k++)p.push([grab(e.g,10+k)[0],grab(e.g,20+k)[0],grab(e.g,30+k)[0]||0]);polys.push({layer:e.layer,p});}
  }
  return polys.filter(q=>q.p.length&&q.p.every(v=>isFinite(v[0])&&isFinite(v[1])&&isFinite(v[2])));
}
function layersOf(polys){const m=new Map();for(const q of polys){const o=m.get(q.layer)||{n:0,zero:0};o.n++;if(q.p.every(v=>v[2]===0))o.zero++;m.set(q.layer,o);}return m;}
function ptsFrom(polys,skip,step){
  const nonzero=polys.some(q=>q.p.some(v=>v[2]!==0));let out=[],omit=0;
  for(const q of polys){
    if(skip.has(q.layer))continue;
    if(nonzero&&q.p.every(v=>v[2]===0)){omit++;continue;}
    const p=q.p;out.push(p[0]);
    for(let k=1;k<p.length;k++){const a=p[k-1],b=p[k],n=Math.ceil(Math.hypot(b[0]-a[0],b[1]-a[1])/step);
      for(let s=1;s<n;s++)out.push([a[0]+(b[0]-a[0])*s/n,a[1]+(b[1]-a[1])*s/n,a[2]+(b[2]-a[2])*s/n]);out.push(b);}
  }
  return{pts:out,omit};
}
function parseXYZ(txt){
  const out=[];for(const raw of txt.split(/\r?\n/)){const l=raw.trim();if(!l||l[0]==='#')continue;
    const p=(l.includes(';')?l.split(';').map(v=>v.replace(',','.')):l.includes('\t')?l.split('\t').map(v=>v.replace(',','.')):l.split(/[,\s]+/)).map(Number);
    if(p.length>=3&&p.slice(0,3).every(isFinite))out.push(p.slice(0,3));}
  return out;
}
function niceCell(c){const s=[1,2,2.5,5,10,20,25,50,100,200,250,500];return s.find(v=>v>=c)||Math.ceil(c/100)*100;}
function gridFromPts(pts,maxCells,cellIn){
  let x0=Infinity,y0=Infinity,x1=-Infinity,y1=-Infinity;
  for(const p of pts){if(p[0]<x0)x0=p[0];if(p[0]>x1)x1=p[0];if(p[1]<y0)y0=p[1];if(p[1]>y1)y1=p[1];}
  const cell=cellIn||niceCell(Math.sqrt((x1-x0)*(y1-y0)/maxCells));
  x0=Math.floor(x0/cell)*cell;y0=Math.floor(y0/cell)*cell;
  const nx=Math.floor((x1-x0)/cell)+1,ny=Math.floor((y1-y0)/cell)+1,z=new Float64Array(nx*ny).fill(NaN);
  // deduplicar en planta
  const seen=new Set(),P=[];for(const p of pts){const k=Math.round(p[0]*100)+'_'+Math.round(p[1]*100);if(!seen.has(k)){seen.add(k);P.push(p);}}
  const co=new Float64Array(P.length*2);P.forEach((p,k)=>{co[2*k]=p[0]-x0;co[2*k+1]=p[1]-y0;});
  const tri=new Delaunator(co).triangles;
  for(let t=0;t<tri.length;t+=3){
    const a=P[tri[t]],b=P[tri[t+1]],c=P[tri[t+2]];
    const det=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);if(Math.abs(det)<1e-9)continue;
    const i0=Math.max(0,Math.ceil((Math.min(a[0],b[0],c[0])-x0)/cell)),i1=Math.min(nx-1,Math.floor((Math.max(a[0],b[0],c[0])-x0)/cell));
    const j0=Math.max(0,Math.ceil((Math.min(a[1],b[1],c[1])-y0)/cell)),j1=Math.min(ny-1,Math.floor((Math.max(a[1],b[1],c[1])-y0)/cell));
    for(let j=j0;j<=j1;j++){const y=y0+j*cell;for(let i=i0;i<=i1;i++){const x=x0+i*cell;
      const l1=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/det,l2=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/det,l3=1-l1-l2;
      if(l1>=-1e-9&&l2>=-1e-9&&l3>=-1e-9)z[j*nx+i]=l1*a[2]+l2*b[2]+l3*c[2];}}
  }
  return{nx,ny,cell,x0,y0,z};
}
function slopeGrid(T){const{nx,ny,cell,z}=T,s=new Float32Array(nx*ny);
  for(let j=0;j<ny;j++)for(let i=0;i<nx;i++){const iL=Math.max(0,i-1),iR=Math.min(nx-1,i+1),jD=Math.max(0,j-1),jU=Math.min(ny-1,j+1);
    const gx=(z[j*nx+iR]-z[j*nx+iL])/((iR-iL)*cell),gy=(z[jU*nx+i]-z[jD*nx+i])/((jU-jD)*cell);s[j*nx+i]=Math.atan(Math.hypot(gx,gy))/RAD;}
  return s;}
/* caída bajo la corona (m) para corona rectangular rotada: caras a ángulo de reposo y bermas */
function dropGrid(T,G){
  const{nx,ny,cell,x0,y0}=T,ta=Math.tan(G.alfa*RAD),a=G.h/ta,per=a+G.b,c=Math.cos(G.rot*RAD),s=Math.sin(G.rot*RAD),out=new Float64Array(nx*ny);
  for(let j=0;j<ny;j++){const dy=y0+j*cell-G.cy;for(let i=0;i<nx;i++){const dx=x0+i*cell-G.cx;
    const u=dx*c+dy*s,v=-dx*s+dy*c,d=Math.max(Math.abs(u)-G.ax/2,Math.abs(v)-G.ay/2);
    if(d<=0){out[j*nx+i]=0;continue;}const k=Math.floor(d/per),r=d-k*per;out[j*nx+i]=k*G.h+(r<a?r*ta:G.h);}}
  return out;}
function volAt(T,dr,Zc){const z=T.z,A=T.cell*T.cell;let V=0,zmin=Infinity;
  for(let k=0;k<z.length;k++){const e=Zc-dr[k]-z[k];if(e>0){V+=e;if(z[k]<zmin)zmin=z[k];}}
  return{V:V*A/1e6,H:isFinite(zmin)?Zc-zmin:0};}
function zRange(T){let lo=Infinity,hi=-Infinity;for(const v of T.z)if(isFinite(v)){if(v<lo)lo=v;if(v>hi)hi=v;}return[lo,hi];}
function solveZc(T,dr,target,key){let[lo,hi]=zRange(T);hi+=1500;
  for(let it=0;it<48;it++){const m=(lo+hi)/2;if(volAt(T,dr,m)[key]<target)lo=m;else hi=m;}return(lo+hi)/2;}
/* modo altura máxima: la corona más chica que, con H = Hmax, recibe el volumen; si ninguna cabe, la de mayor capacidad */
function solveScale(T,G,V,Hmax){
  let x0=Infinity,x1=-Infinity,y0=Infinity,y1=-Infinity;
  for(let j=0;j<T.ny;j++)for(let i=0;i<T.nx;i++)if(isFinite(T.z[j*T.nx+i])){const x=T.x0+i*T.cell,y=T.y0+j*T.cell;if(x<x0)x0=x;if(x>x1)x1=x;if(y<y0)y0=y;if(y>y1)y1=y;}
  const c=Math.abs(Math.cos(G.rot*RAD)),s=Math.abs(Math.sin(G.rot*RAD)),ex=(G.ax*c+G.ay*s)/2,ey=(G.ax*s+G.ay*c)/2;
  const smax=Math.max(0.05,Math.min((G.cx-x0)/ex,(x1-G.cx)/ex,(G.cy-y0)/ey,(y1-G.cy)/ey));
  const vAt=m=>{const g={...G,ax:G.ax*m,ay:G.ay*m},dr=dropGrid(T,g);return volAt(T,dr,solveZc(T,dr,Hmax,'H')).V;};
  const N=24,scan=[];let prev=0.03,bv=-1;
  for(let q=1;q<=N;q++){const m=0.03+(smax-0.03)*q/N,v=vAt(m);scan.push([m,v]);if(v>bv)bv=v;
    if(v>=V){let lo=prev,hi=m;for(let it=0;it<18;it++){const md=(lo+hi)/2;if(vAt(md)<V)lo=md;else hi=md;}return{s:hi,capped:false};}
    prev=m;}
  return{s:scan.find(p=>p[1]>=0.98*bv)[0],capped:true};
}
function evaluate(T,SL,dr,Zc,h){
  const{nx,ny,z}=T,A=T.cell*T.cell,th=new Float32Array(nx*ny);let V=0,n=0,hm=0,zmin=Infinity,edge=false,ss=0,smax=0;const cls=[0,0,0,0];
  for(let j=0;j<ny;j++)for(let i=0;i<nx;i++){const k=j*nx+i,e=Zc-dr[k]-z[k];
    if(e>0){th[k]=e;V+=e;n++;if(e>hm)hm=e;if(z[k]<zmin)zmin=z[k];const s=SL[k];if(isFinite(s)){ss+=s;if(s>smax)smax=s;cls[s<10?0:s<25?1:s<32?2:3]++;}
      if(i===0||j===0||i===nx-1||j===ny-1||!isFinite(z[k-1]??NaN)||!isFinite(z[k+1]??NaN)||!isFinite(z[k-nx]??NaN)||!isFinite(z[k+nx]??NaN))edge=true;}}
  const Ht=n?Zc-zmin:0,lev=[];
  if(n){const NL=Math.ceil(Ht/h-1e-9);for(let q=0;q<NL;q++)lev.push(0);
    for(let k=0;k<z.length;k++){const e=th[k];if(e<=0)continue;const bot=z[k],top=z[k]+e;
      for(let q=Math.max(0,Math.floor((Zc-top)/h));q<NL;q++){const hi=Zc-q*h,lo=hi-h;const o=Math.min(hi,top)-Math.max(lo,bot);if(o>0)lev[q]+=o;if(lo<=bot)break;}}
    for(let q=0;q<lev.length;q++)lev[q]*=A/1e6;}
  return{V:V*A/1e6,A:n*A/1e4,n,hmax:hm,Htot:Ht,nlev:n?Math.ceil(Ht/h-1e-9):0,smean:n?ss/n:0,smax,cls,edge,th,lev,Zc};
}
/* curvas de nivel por marching squares, unidas en polilíneas */
function contours(T,f,level){
  const{nx,ny,cell,x0,y0}=T,segs=[],P=new Map();
  const tab=[[],[[3,0]],[[0,1]],[[3,1]],[[1,2]],[[3,2],[0,1]],[[0,2]],[[3,2]],[[2,3]],[[2,0]],[[2,1],[3,0]],[[2,1]],[[1,3]],[[1,0]],[[0,3]],[]];
  const pt=(i,j,e)=>{let k,ax,ay,bx,by;
    if(e===0){k='h'+(j*nx+i);ax=i;ay=j;bx=i+1;by=j;}else if(e===2){k='h'+((j+1)*nx+i);ax=i;ay=j+1;bx=i+1;by=j+1;}
    else if(e===3){k='v'+(j*nx+i);ax=i;ay=j;bx=i;by=j+1;}else{k='v'+(j*nx+i+1);ax=i+1;ay=j;bx=i+1;by=j+1;}
    if(!P.has(k)){const va=f[ay*nx+ax],vb=f[by*nx+bx],t=(level-va)/(vb-va);P.set(k,[x0+(ax+(bx-ax)*t)*cell,y0+(ay+(by-ay)*t)*cell]);}return k;};
  for(let j=0;j<ny-1;j++)for(let i=0;i<nx-1;i++){
    const a=f[j*nx+i],b=f[j*nx+i+1],c=f[(j+1)*nx+i+1],d=f[(j+1)*nx+i];if(!(isFinite(a)&&isFinite(b)&&isFinite(c)&&isFinite(d)))continue;
    const idx=(a>level?1:0)|(b>level?2:0)|(c>level?4:0)|(d>level?8:0);for(const s of tab[idx])segs.push([pt(i,j,s[0]),pt(i,j,s[1])]);}
  const adj=new Map();segs.forEach((s,n)=>{for(const k of s){if(!adj.has(k))adj.set(k,[]);adj.get(k).push(n);}});
  const used=new Uint8Array(segs.length),lines=[];
  for(let n=0;n<segs.length;n++){if(used[n])continue;used[n]=1;const line=[segs[n][0],segs[n][1]];
    for(const dir of[1,0]){for(;;){const end=dir?line[line.length-1]:line[0];const nx2=(adj.get(end)||[]).find(m=>!used[m]);if(nx2==null)break;used[nx2]=1;
      const s=segs[nx2],o=s[0]===end?s[1]:s[0];if(dir)line.push(o);else line.unshift(o);}}
    lines.push(line.map(k=>P.get(k)));}
  return lines;
}
function dxfOut(layers){
  const o=['0','SECTION','2','ENTITIES'];
  for(const L of layers)for(const ln of L.lines){
    const is3=L.z3;o.push('0','POLYLINE','8',L.name,'62',String(L.color),'66','1','10','0','20','0','30',is3?'0':String(L.elev(ln)),'70',String((is3?8:0)|(ln.closed?1:0)));
    for(const p of ln){o.push('0','VERTEX','8',L.name,'10',p[0].toFixed(3),'20',p[1].toFixed(3),'30',(is3?p[2]:L.elev(ln)).toFixed(3),'70',is3?'32':'0');}
    o.push('0','SEQEND','8',L.name);}
  o.push('0','ENDSEC','0','EOF');return o.join('\n');
}
/* rampa en el levante k (1 = el de la corona). rp={k,W,g(%),lado:'S'|'N'|'E'|'O',sent:1|-1,pos,tipo:'dentro'|'adosada'}
   Devuelve la caída modificada y la línea de eje (x,y,z). */
function rampLocal(G,rp,x,y){
  const c=Math.cos(G.rot*RAD),s=Math.sin(G.rot*RAD),dx=x-G.cx,dy=y-G.cy,u=dx*c+dy*s,v=-dx*s+dy*c;
  let d,t;
  if(rp.lado==='S'){d=-v-G.ay/2;t=u;}else if(rp.lado==='N'){d=v-G.ay/2;t=-u;}else if(rp.lado==='E'){d=u-G.ax/2;t=v;}else{d=-u-G.ax/2;t=-v;}
  return[d,t*rp.sent];
}
function rampXY(G,rp,d,t){
  t*=rp.sent;let u,v;
  if(rp.lado==='S'){v=-(d+G.ay/2);u=t;}else if(rp.lado==='N'){v=d+G.ay/2;u=-t;}else if(rp.lado==='E'){u=d+G.ax/2;v=t;}else{u=-(d+G.ax/2);v=-t;}
  const c=Math.cos(G.rot*RAD),s=Math.sin(G.rot*RAD);return[G.cx+u*c-v*s,G.cy+u*s+v*c];
}
function applyRamp(T,G,Zc,DR,rp){
  const{nx,ny,cell,x0,y0}=T,ta=Math.tan(G.alfa*RAD),a=G.h/ta,per=a+G.b,gr=rp.g/100;
  const d0=(rp.k-1)*per,Ztop=Zc-(rp.k-1)*G.h,L=G.h/gr,tEnd=rp.pos+L/2,tSta=tEnd-L,out=Float64Array.from(DR);
  const zr=t=>Ztop-(tEnd-t)*gr;
  for(let j=0;j<ny;j++)for(let i=0;i<nx;i++){
    const k=j*nx+i,[d,t]=rampLocal(G,rp,x0+i*cell,y0+j*cell),zd=Zc-DR[k];let z;
    if(rp.tipo==='dentro'){
      if(t>tEnd)continue;
      if(t<tSta)z=Ztop-G.h+(tSta-t)*ta;
      else z=zr(t);
      z+=Math.max(0,(d0-rp.W)-d)*ta-Math.max(0,d-d0)*ta;
      z=Math.max(z,Ztop-G.h);/* nunca bajo el pie del levante */
      if(z<zd)out[k]=Zc-z;
    }else{
      if(d<d0-1)continue;
      z=(t>tEnd?Ztop-(t-tEnd)*ta:zr(t))-Math.max(0,d-(d0+rp.W))*ta;
      if(z>zd)out[k]=Zc-z;
    }
  }
  const dc=rp.tipo==='dentro'?d0-rp.W/2:d0+rp.W/2,eje=[];
  for(let q=0;q<=20;q++){const t=tSta+L*q/20,p=rampXY(G,rp,dc,t);eje.push([p[0],p[1],zr(t)]);}
  return{DR:out,eje,L};
}
