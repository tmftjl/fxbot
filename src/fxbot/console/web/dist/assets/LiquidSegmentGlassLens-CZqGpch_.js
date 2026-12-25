import{r as Qt,j as No}from"./index-CB9I3som.js";const Va=["TopLeft","TopRight","BottomRight","BottomLeft"];function Ka(o,e,l){const d=o.borderTopLeftRadius;return!d.includes("%")&&!d.includes(" ")&&d===o.borderTopRightRadius&&d===o.borderBottomRightRadius&&d===o.borderBottomLeftRadius?Math.min(parseFloat(d)||0,e/2,l/2):Va.map(c=>{const[i="0",S=i]=o[`border${c}Radius`].split(" ");return{x:Math.max(0,It(i,e)),y:Math.max(0,It(S,l))}})}const Ia=o=>typeof o=="number"?o>0:o.some(e=>e.x>0&&e.y>0),Ja=(o,e)=>typeof o=="number"?Math.max(0,o-e):o.map(l=>({x:Math.max(0,l.x-e),y:Math.max(0,l.y-e)})),ao=o=>!!o&&o!=="transparent"&&!/rgba\(.*,\s*0\)$/.test(o)&&!/\/\s*0\)$/.test(o);function xt(o,e){const l=[];let d=0,c=0;for(let i=0;i<o.length;i++){const S=o[i];S==="("?d++:S===")"?d--:S===e&&d===0&&(l.push(o.slice(c,i)),c=i+1)}return l.push(o.slice(c)),l.map(i=>i.trim()).filter(Boolean)}const It=(o,e)=>o.endsWith("%")?e*parseFloat(o)/100:parseFloat(o)||0;function _t(o,e){if(!o)return e/2;const l=/^calc\(([-\d.]+)% ([+-]) ([\d.]+)px\)$/.exec(o);return l?e*Number(l[1])/100+(l[2]==="-"?-1:1)*Number(l[3]):/^-?[\d.]/.test(o)?It(o,e):o==="left"||o==="top"?0:o==="right"||o==="bottom"?e:e/2}function Uo(o,e,l){const d=xt(o," ");let[c,i]=d;const[,,S,x]=d;return x?[c==="right"?e-_t(i,e):_t(i,e),S==="bottom"?l-_t(x,l):_t(x,l)]:((c==="top"||c==="bottom"||i==="left"||i==="right")&&([c,i]=[i,c]),[_t(c,e),_t(i,l)])}const ba=new WeakMap;function Gt(o,e=""){const l=ba.get(o);if(l&&l.key===e)return l.ok;let d=!1;try{const c=document.createElement("canvas");c.width=c.height=1;const i=c.getContext("2d",{willReadFrequently:!0});i&&(i.drawImage(o,0,0,1,1),i.getImageData(0,0,1,1),d=!0)}catch{}return ba.set(o,{key:e,ok:d}),d}const Po=new WeakMap;function Xo(o,e){if(o.complete)return o.naturalWidth>0;if(!e)return!1;let l=Po.get(o);if(!l){const d=new Set;l=d,Po.set(o,d),o.addEventListener("load",()=>{Po.delete(o),d.forEach(c=>{c()})},{once:!0})}return l.add(e),!1}const Qa=o=>{try{const e=new URL(o,location.href);return e.protocol==="data:"||e.protocol==="blob:"||e.origin===location.origin}catch{return!1}},xo=new Map;function Da(o){let e=xo.get(o);return e||(xo.size>200&&xo.clear(),e=new Image,Qa(o)||(e.crossOrigin="anonymous"),e.decoding="async",e.src=o,xo.set(o,e)),e}function va(o,e,l,d,c,i,S){const x=S.objectFit;let B=c.w,h=c.h;if(x!=="fill"){const F=Math.min(c.w/l,c.h/d),X=x==="cover"?Math.max(c.w/l,c.h/d):x==="none"?1:x==="scale-down"?Math.min(1,F):F;B=l*X,h=d*X}const[p,y]=Uo(S.objectPosition,c.w-B,c.h-h),k=Ia(i)||B>c.w+.5||h>c.h+.5;k&&(o.save(),o.beginPath(),o.roundRect(c.x,c.y,c.w,c.h,i),o.clip()),o.drawImage(e,c.x+p,c.y+y,B,h),k&&o.restore()}const ya=new WeakMap;let Ma=!1;function Za(o,e,l,d,c,i){if(Ma)return;const S=`${l}|${i}|${Math.round(d.w)}x${Math.round(d.h)}`;let x=ya.get(e);if(!x||x.key!==S){const B=e.cloneNode(!0),h=[e,...e.querySelectorAll("*")],p=[B,...B.querySelectorAll("*")];h.forEach((k,F)=>{const X=getComputedStyle(k),E=p[F];E.removeAttribute("class"),E.style.fill=X.fill,E.style.stroke=X.stroke,E.style.animation="none"}),B.setAttribute("xmlns","http://www.w3.org/2000/svg"),B.setAttribute("width",String(d.w)),B.setAttribute("height",String(d.h)),B.style.color=l;const y=new Image;y.src=`data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(B))}`,x={key:S,image:y},ya.set(e,x)}Xo(x.image,c)&&(Gt(x.image)?o.drawImage(x.image,d.x,d.y,d.w,d.h):Ma=!0)}function Sa(o,e){const l=[];for(const d of o){const c=xt(d," "),i=[];for(;c.length&&/^-?[\d.]+(%|px)$/.test(c[c.length-1]);)i.unshift(c.pop());if(!c.length)continue;const S=c.join(" ").replace(/currentcolor/gi,e);i.length||l.push({color:S,at:null,px:!1});for(const x of i)l.push({color:S,at:parseFloat(x),px:x.endsWith("px")})}return l.length>1?l:null}function Oa(o,e){var X;const l=/^url\((['"]?)(.*)\1\)$/.exec(o);if(l)return{kind:"url",src:l[2]};const d=/^(repeating-)?(linear|radial)-gradient\(([\s\S]*)\)$/.exec(o);if(!d)return null;const c=!!d[1],i=xt(d[3],","),S=i[0]??"",x=S.replace(/\bin\s+[\w-]+(\s+\w+\s+hue)?/i,"").trim(),B=x===""&&S!=="";if(d[2]==="linear"){let E=Math.PI,O="",N=B;if(/^to\s/.test(x)){const P=/top/.test(x)?"t":/bottom/.test(x)?"b":"",Z=/left/.test(x)?"l":/right/.test(x)?"r":"";P&&Z?O=P+Z:E={t:0,r:Math.PI/2,b:Math.PI,l:Math.PI*1.5}[P||Z]??Math.PI,N=!0}else if(/^-?[\d.]+(deg|grad|rad|turn)$/.test(x)){const P=parseFloat(x);E=x.endsWith("turn")?P*Math.PI*2:x.endsWith("grad")?P*Math.PI/200:x.endsWith("rad")?P:P*Math.PI/180,N=!0}const b=Sa(N?i.slice(1):i,e);return b&&{kind:"linear",repeating:c,stops:b,angle:E,corner:O}}const h=B||/^(circle|ellipse|closest-|farthest-|at\s|-?[\d.]+(px|%))/.test(x),[p="",y="center"]=h?x.split(/\s*\bat\s+/):[],k=p.match(/-?[\d.]+(px|%)/g)??[],F=Sa(h?i.slice(1):i,e);return F&&{kind:"radial",repeating:c,stops:F,circle:/circle/.test(p)||k.length===1,extent:((X=/(closest|farthest)-(side|corner)/.exec(p))==null?void 0:X[0])??"farthest-corner",size:k,at:y}}const bo=new Map;function en(o){const e=o.backgroundImage,l=/currentcolor/i.test(e)?`${e}|${o.color}`:e;let d=bo.get(l);return d||(bo.size>300&&bo.clear(),d=xt(e,",").map(c=>Oa(c,o.color)),bo.set(l,d)),d}function Ta(o){const e=/^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)/.exec(o);if(e)return`rgba(${e[1]}, ${e[2]}, ${e[3]}, 0)`;const l=/^([a-z-]+\([^/)]+?)\s*(\/[^)]*)?\)$/.exec(o);return l?`${l[1]} / 0)`:o}function Ea(o,e,l,d=1){const c=o.map(p=>p.at===null?null:p.px?p.at/Math.max(e,1e-6):p.at/100);c[0]===null&&(c[0]=0),c[c.length-1]===null&&(c[c.length-1]=1);for(let p=1;p<c.length;p++){if(c[p]===null){let y=p;for(;c[y]===null;)y++;const k=c[p-1],F=Math.max(c[y],k);for(let X=p;X<y;X++)c[X]=k+(F-k)*(X-p+1)/(y-p+1)}c[p]=Math.max(c[p],c[p-1])}let i=[];o.forEach((p,y)=>{const k=c[y],F=o[y-1],X=o[y+1],E=!ao(p.color),O=E&&!!F&&ao(F.color),N=E&&!!X&&ao(X.color);O&&i.push([k,Ta(F.color)]),N&&i.push([k,Ta(X.color)]),!O&&!N&&i.push([k,p.color])});let S=i[0][0],x=i[i.length-1][0];const B=x-S;if(l&&B>1e-4){const p=Math.floor(-S/B),y=Math.ceil((d-S)/B)-p;if(y>200)return null;const k=i;i=[];for(let F=p;F<p+y;F++)for(const[X,E]of k)i.push([X+F*B,E]);S+=p*B,x=S+y*B}const h=Math.max(x-S,.02/Math.max(e,1e-6));return{from:S,to:S+h,stops:i.map(([p,y])=>[Math.min(1,Math.max(0,(p-S)/h)),y])}}function za(o,e,l,d){if(e.kind==="linear"){let X=e.angle;if(e.corner){const W=Math.atan2(d,l);X={tr:W,br:Math.PI-W,bl:Math.PI+W,tl:-W}[e.corner]??W}const E=Math.sin(X),O=Math.cos(X),N=Math.abs(l*E)+Math.abs(d*O),b=Ea(e.stops,N,e.repeating);if(!b)return;const P=W=>l/2+E*N*(W-.5),Z=W=>d/2-O*N*(W-.5),g=o.createLinearGradient(P(b.from),Z(b.from),P(b.to),Z(b.to));for(const[W,V]of b.stops)g.addColorStop(W,V);o.fillStyle=g,o.fillRect(0,0,l,d);return}const[c,i]=Uo(e.at,l,d),S=[Math.abs(c),Math.abs(l-c)],x=[Math.abs(i),Math.abs(d-i)],B=e.extent.startsWith("closest")?Math.min:Math.max;let h=B(...S),p=B(...x);if(e.size.length?(h=It(e.size[0],l),p=e.size[1]?It(e.size[1],d):h):e.circle?h=p=e.extent.endsWith("corner")?Math.hypot(h,p):B(h,p):e.extent.endsWith("corner")&&(h*=Math.SQRT2,p*=Math.SQRT2),h<.01||p<.01)return;const y=Ea(e.stops,h,e.repeating,Math.hypot(Math.max(...S)/h,Math.max(...x)/p));if(!y)return;const k=Math.max(0,h*y.from),F=o.createRadialGradient(0,0,k,0,0,Math.max(h*y.to,k+.001));for(const[X,E]of y.stops)F.addColorStop(X,E);o.save(),o.translate(c,i),o.scale(1,p/h),o.fillStyle=F,o.fillRect(-c,-i*h/p,l,d*h/p),o.restore()}function tn(o,e,l,d,c){const i=en(e),S=xt(e.backgroundSize,","),x=xt(e.backgroundPosition,","),B=xt(e.backgroundRepeat,",");for(let h=i.length-1;h>=0;h--){const p=i[h];if(!p)continue;let y=null,k=l.w,F=l.h;if(p.kind==="url"){if(y=Da(p.src),!Xo(y,c)||!Gt(y))continue;k=y.naturalWidth,F=y.naturalHeight}const X=S[h%S.length]??"auto";if(X==="cover"||X==="contain"){const U=(X==="cover"?Math.max:Math.min)(l.w/k,l.h/F);k*=U,F*=U}else{const[U="auto",$="auto"]=xt(X," "),Te=k/F;U!=="auto"&&(k=It(U,l.w)),$!=="auto"&&(F=It($,l.h)),y&&U!=="auto"&&$==="auto"&&(F=k/Te),y&&U==="auto"&&$!=="auto"&&(k=F*Te)}if(!(k>=.5&&F>=.5))continue;const[E,O]=Uo(x[h%x.length]??"0% 0%",l.w-k,l.h-F),N=B[h%B.length]??"repeat",[b,P=b]=N.split(" "),Z=N!=="repeat-y"&&b!=="no-repeat",g=N!=="repeat-x"&&P!=="no-repeat",W=l.x+E,V=l.y+O,ee=Z?Math.floor((d.x-W)/k):0,Y=Z?Math.floor((d.x+d.w-W-.01)/k):0,K=g?Math.floor((d.y-V)/F):0,ie=g?Math.floor((d.y+d.h-V-.01)/F):0;if(!((Y-ee+1)*(ie-K+1)>400))try{for(let U=K;U<=ie;U++)for(let $=ee;$<=Y;$++)o.save(),o.translate(W+$*k,V+U*F),y?o.drawImage(y,0,0,k,F):za(o,p,k,F),o.restore()}catch{o.restore()}}}function on(o,e,l,d,c,i,S,x){const B=e.textContent??"";let h=B.replace(/\s+/g," ").trim();if(!h)return;x.selectNodeContents(e);const p=[...x.getClientRects()].filter(P=>P.width>.5);if(!p.some(S))return;const y=l.textTransform;y==="uppercase"?h=h.toLocaleUpperCase(i):y==="lowercase"?h=h.toLocaleLowerCase(i):y==="capitalize"&&(h=h.replace(/(^|\s)(\S)/g,(P,Z,g)=>Z+g.toUpperCase()));const k=l.direction==="rtl";o.font=`${l.fontStyle} ${l.fontWeight} ${l.fontSize} ${l.fontFamily}`,"letterSpacing"in o&&(o.letterSpacing=l.letterSpacing==="normal"?"0px":l.letterSpacing),o.direction=k?"rtl":"ltr",o.textAlign="left",o.fillStyle=l.color,o.textBaseline="alphabetic";const F=o.measureText("Hgİş"),X=F.fontBoundingBoxAscent,E=F.fontBoundingBoxDescent,O=o.measureText(" ").width,N=h.split(" ");let b=0;p.forEach((P,Z)=>{let g="";if(Z===p.length-1)g=N.slice(b).join(" ");else for(;b<N.length;){const ee=g?`${g} ${N[b]}`:N[b];if(g&&o.measureText(ee).width>P.width+1)break;g=ee,b++}if(!g||!S(P))return;const W=Z===0&&!k&&/^\s/.test(B)&&P.width-o.measureText(g).width>O*.5?O:0,V=P.top-c+(P.height-(X+E))/2+X;o.fillText(g,P.left-d+W,V)})}let wt;function an(o,e,l,d){const c=o.getTransform(),i=c.a,S=c.d,x=Math.max(0,Math.floor(e.x*i+c.e)),B=Math.max(0,Math.floor(e.y*S+c.f)),h=Math.min(o.canvas.width,Math.ceil((e.x+e.w)*i+c.e))-x,p=Math.min(o.canvas.height,Math.ceil((e.y+e.h)*S+c.f))-B;if(h<1||p<1)return;const y=Math.ceil(d*i*3);wt??(wt=document.createElement("canvas")),wt.width=h+2*y,wt.height=p+2*y;const k=wt.getContext("2d");k&&(k.imageSmoothingEnabled=!1,k.drawImage(o.canvas,x,B,h,p,y,y,h,p),k.drawImage(wt,y,y,1,p,0,y,y,p),k.drawImage(wt,y+h-1,y,1,p,y+h,y,y,p),k.drawImage(wt,0,y,h+2*y,1,0,0,h+2*y,y),k.drawImage(wt,0,y+p-1,h+2*y,1,0,y+p,h+2*y,y),o.save(),o.beginPath(),o.roundRect(e.x,e.y,e.w,e.h,l),o.clip(),o.setTransform(1,0,0,1,0,0),o.globalAlpha=1,o.clearRect(x,B,h,p),o.filter=`blur(${d*i}px)`,o.drawImage(wt,x-y,B-y),o.restore())}function nn(o,e){const l=o.maskImage||o.webkitMaskImage;if(!l||l==="none"||!l.includes("gradient(")||xt(l,",").length!==1)return null;const d=o.maskSize||"auto",c=o.maskPosition||"0% 0%";if(d!=="auto"&&d!=="auto auto"||!/^(0%|0px) (0%|0px)$/.test(c))return null;const S=/gradient\(\s*(to\s+(left|right)\s*,|(90|270|-90)deg)/.test(l)?e.w:e.h,x=l.replace(/calc\(\s*(-?[\d.]+)%\s*([+-])\s*([\d.]+)px\s*\)/g,(h,p,y,k)=>`${S*Number(p)/100+(y==="-"?-1:1)*Number(k)}px`);if(x.includes("calc("))return null;const B=Oa(x,o.color);return B&&B.kind!=="url"?B:null}const Io=[];let Zt=0;function sn(o,e,l,d){const c=o.getTransform(),i=Math.max(0,Math.floor(e.x*c.a+c.e)),S=Math.max(0,Math.floor(e.y*c.d+c.f)),x=Math.min(o.canvas.width,Math.ceil((e.x+e.w)*c.a+c.e))-i,B=Math.min(o.canvas.height,Math.ceil((e.y+e.h)*c.d+c.f))-S;if(x<1||B<1)return;Io[Zt]||(Io[Zt]=[document.createElement("canvas"),document.createElement("canvas")]);const h=Io[Zt],p=h.map(F=>(F.width=x,F.height=B,F.getContext("2d"))),[y,k]=p;if(!y||!k)return void d();y.drawImage(o.canvas,i,S,x,B,0,0,x,B),o.save(),o.beginPath(),o.rect(e.x,e.y,e.w,e.h),o.clip(),Zt++;try{d()}finally{Zt--,o.restore()}k.drawImage(o.canvas,i,S,x,B,0,0,x,B);try{for(const[F,X]of[[y,"destination-out"],[k,"destination-in"]])F.globalCompositeOperation=X,F.setTransform(c.a,0,0,c.d,c.e-i+e.x*c.a,c.f-S+e.y*c.d),za(F,l,e.w,e.h),F.setTransform(1,0,0,1,0,0),F.globalCompositeOperation="source-over"}catch{return}o.save(),o.setTransform(1,0,0,1,0,0),o.globalAlpha=1,o.filter="none",o.clearRect(i,S,x,B),o.drawImage(h[0],i,S),o.globalCompositeOperation="lighter",o.drawImage(h[1],i,S),o.restore()}function rn(o,e){const l=o.position!=="static",d=(l||e)&&o.zIndex!=="auto"&&parseInt(o.zIndex,10)||0;return d?[d<0?0:3,d]:[l||o.opacity!=="1"||o.transform!=="none"||o.filter!=="none"||o.isolation==="isolate"||(o.backdropFilter||"none")!=="none"?2:1,0]}function ln(o,e){if(!o||o==="none")return null;const l=/^path\((?:[a-z-]+\s*,\s*)?["'](.*)["']\)$/s.exec(o);if(l){const E=new Path2D;return E.addPath(new Path2D(l[1]),new DOMMatrix().translate(e.x,e.y)),E}const d=/^inset\((.*)\)$/s.exec(o);if(!d)return null;const[c,i=""]=d[1].split(/\s+round\s+/),S=(E,O)=>E.endsWith("%")?parseFloat(E)/100*O:parseFloat(E)||0,x=c.trim().split(/\s+/),B=S(x[0],e.h),h=S(x[1]??x[0],e.w),p=S(x[2]??x[0],e.h),y=S(x[3]??x[1]??x[0],e.w),k=Math.max(0,e.w-y-h),F=Math.max(0,e.h-B-p),X=new Path2D;return X.roundRect(e.x+y,e.y+B,k,F,Math.min(i?S(i.trim().split(/\s+/)[0],Math.min(k,F)):0,k/2,F/2)),X}const cn=["Top","Right","Bottom","Left"],Wt=(o,e)=>[2*o[0]-e[0],2*o[1]-e[1]],ka=o=>o.width<=0||o.height<=0||o.width<=1&&o.height<=1;let eo;function un(o){if((eo==null?void 0:eo.of)===o)return eo.is;let e;try{e=Intl.getCanonicalLocales(o)[0]}catch{}return eo={of:o,is:e},e}function hn(o,e,l){const{origin:d,region:c,pinnedIn:i,skip:S,onStale:x,cacheKey:B=document.documentElement.className,found:h}=l,p=d.left,y=d.top,k=[],F=b=>!c||b.right>c.left&&b.left<c.right&&b.bottom>c.top&&b.top<c.bottom,X=un(document.documentElement.lang),E=document.createRange(),O=(b,P,Z=!1,g=getComputedStyle(b),W)=>{if(S!=null&&S(b)||g.display==="none"||g.visibility==="hidden")return;const V=P*Number(g.opacity);if(V<.01)return;if(!Z&&b!==e&&(g.position==="fixed"||g.position==="sticky")){k.push({element:b,opacity:P}),h==null||h.pinned.push(b);return}const ee=()=>{const U=/flex|grid/.test(g.display),$=[];if(g.contentVisibility==="hidden")return;const Te=b instanceof HTMLDetailsElement&&!b.open?b.querySelector(":scope > summary"):void 0;for(const ne of b.childNodes){if(Te!==void 0&&ne!==Te)continue;if(!(ne instanceof Element)){$.push({node:ne,childStyle:null,layer:1,z:0});continue}const xe=getComputedStyle(ne);let Pe;if(xe.position!=="fixed"&&xe.position!=="sticky"&&xe.display!=="contents"&&(Pe=ne.getBoundingClientRect(),ka(Pe)||!F(Pe)))continue;const[Ie,tt]=rn(xe,U);$.push({node:ne,childStyle:xe,layer:Ie,z:tt,rect:Pe})}$.sort((ne,xe)=>ne.layer-xe.layer||ne.z-xe.z);for(const{node:ne,childStyle:xe,rect:Pe}of $)xe?O(ne,V,!1,xe,Pe):ne.nodeType===Node.TEXT_NODE&&(o.globalAlpha=V,on(o,ne,g,p,y,X,F,E))};if(g.display==="contents"){ee();return}const Y=W??b.getBoundingClientRect();if(ka(Y)||!F(Y))return;if(h){if(Z)h.touched=!0;else if(!h.loose){const U=b.style;h.loose=g.animationName!=="none"||g.backgroundImage!=="none"&&g.backgroundAttachment.includes("fixed")||!!U&&!!(U.transform||U.translate||U.rotate||U.scale)}}const K={x:Y.left-p,y:Y.top-y,w:Y.width,h:Y.height},ie=ln(g.clipPath,K);ie&&(o.save(),o.clip(ie));try{const U=nn(g,K);U?sn(o,K,U,()=>N(b,g,Y,K,V,ee)):N(b,g,Y,K,V,ee)}finally{ie&&o.restore()}},N=(b,P,Z,g,W,V)=>{const ee=Ka(P,Z.width,Z.height),Y=/blur\(([\d.]+)px\)/.exec(P.backdropFilter);Y&&an(o,g,ee,Number(Y[1])),o.globalAlpha=W;const K=P.backgroundClip!=="text";if(K&&ao(P.backgroundColor)&&(o.beginPath(),o.roundRect(g.x,g.y,g.w,g.h,ee),o.fillStyle=P.backgroundColor,o.fill()),K&&P.backgroundImage!=="none"){const U={...g};c&&(U.x=Math.max(g.x,c.left-p),U.y=Math.max(g.y,c.top-y),U.w=Math.min(g.x+g.w,c.right-p)-U.x,U.h=Math.min(g.y+g.h,c.bottom-y)-U.y);const $=P.backgroundAttachment.includes("fixed")?{x:-p,y:-y,w:innerWidth,h:innerHeight}:g;o.save(),o.beginPath(),o.roundRect(g.x,g.y,g.w,g.h,ee),o.clip(),tn(o,P,$,U,x),o.restore()}if(P.borderWidth!=="0px"){const U=cn.map(ue=>({width:parseFloat(P[`border${ue}Width`])||0,line:P[`border${ue}Style`],color:P[`border${ue}Color`]})),[$,Te,ne,xe]=U.map(ue=>ue.width),Pe=U.every(ue=>ue.width===$&&ue.line===U[0].line&&ue.color===U[0].color),Ie=[[g.x,g.y],[g.x+g.w,g.y],[g.x+g.w,g.y+g.h],[g.x,g.y+g.h]],tt=[[g.x+xe,g.y+$],[g.x+g.w-Te,g.y+$],[g.x+g.w-Te,g.y+g.h-ne],[g.x+xe,g.y+g.h-ne]];U.forEach(({width:ue,line:Ue,color:Le},Xe)=>{if(!(!(ue>0)||Ue==="none"||!ao(Le)||Pe&&Xe>0)){if(o.save(),o.beginPath(),Pe)o.roundRect(g.x+ue/2,g.y+ue/2,g.w-ue,g.h-ue,Ja(ee,ue/2));else{const[Be,Ke,Ee,_e]=[Ie[Xe],Ie[(Xe+1)%4],tt[(Xe+1)%4],tt[Xe]];Ia(ee)&&(o.roundRect(g.x,g.y,g.w,g.h,ee),o.clip(),o.beginPath());for(const[bt,ht]of[Wt(Be,_e),Wt(Ke,Ee),Wt(Ee,Ke),Wt(_e,Be)])o.lineTo(bt,ht);o.clip(),o.beginPath();const st=[(Be[0]+_e[0])/2,(Be[1]+_e[1])/2],rt=[(Ke[0]+Ee[0])/2,(Ke[1]+Ee[1])/2];o.moveTo(...Wt(st,rt)),o.lineTo(...Wt(rt,st))}o.lineWidth=ue,o.strokeStyle=Le,o.setLineDash(Ue==="dashed"?[4,3]:[]),o.stroke(),o.restore()}})}if(b instanceof SVGSVGElement){Za(o,b,P.color,g,x,B);return}if(b instanceof HTMLCanvasElement){b.width&&b.height&&Gt(b)&&o.drawImage(b,g.x,g.y,g.w,g.h);return}if(b instanceof HTMLImageElement){const U=b.currentSrc||b.src;if(!U)return;const $=b.complete&&b.naturalWidth&&Gt(b,U)?b:Da(U);Xo($,x)&&Gt($,U)&&va(o,$,$.naturalWidth,$.naturalHeight,g,ee,P);return}if(b instanceof HTMLVideoElement){b.readyState>=2&&b.videoWidth&&Gt(b,b.currentSrc)&&va(o,b,b.videoWidth,b.videoHeight,g,ee,P);return}const ie=b!==e&&P.overflow!=="visible"&&b!==document.body&&b!==document.documentElement;ie&&(o.save(),o.beginPath(),o.roundRect(g.x,g.y,g.w,g.h,ee),o.clip()),V(),ie&&o.restore()};O(e,1);for(let b=0;b<k.length;b++){if(i){const P=k[b].element.getBoundingClientRect();if(!(P.right>i.left&&P.left<i.right&&P.bottom>i.top&&P.top<i.bottom))continue}O(k[b].element,k[b].opacity,!0)}o.globalAlpha=1}function et(o,e,{omega:l,zeta:d},c){const i=o.x-e;if(d>.9995){const B=o.v+l*i,h=Math.exp(-l*c);o.x=e+(i+B*c)*h,o.v=(o.v-l*B*c)*h}else{const B=l*Math.sqrt(1-d*d),h=(o.v+d*l*i)/B,p=Math.exp(-d*l*c),y=Math.cos(B*c),k=Math.sin(B*c),F=(i*y+h*k)*p;o.x=e+F,o.v=p*B*(h*y-i*k)-d*l*F}const S=Math.max(1,Math.abs(e)),x=Math.abs(o.x-e)<5e-4*S&&Math.abs(o.v)<.005*S;return x&&(o.x=e,o.v=0),!x}const no={amount:3.55,stack:3,select:.45,selectReach:1.6,selectSpread:1.2,selectLeave:.5,reach:1.65,spread:3,hold:.2,riseSpeed:60,fadeSpeed:5.5,spreadSpeed:5,cover:.9,coverUntil:.1,coverFadeSpeed:10,halo:.35},te={line:1,band:.7,depth:.58,fall:1,soft:1,gain:1.8,dim:.65,under:.08,underFull:.24,reach:.55,reachMin:24,reachMax:96,near:.25,mid:.35,far:.4,bounce:.6,tint:1,fade:600},Oo={...no,reach:.7,spread:.7,riseSpeed:24,coverUntil:.5},dn={hold:.05,riseSpeed:90,fadeSpeed:11,spreadSpeed:10};({...no});({...Oo});const ut={strength:.3,strengthDark:.16,press:1,size:.9,sizeMin:36,sizeMax:180,rise:.24,riseBounce:.2,fade:.42},vo={press:{omega:16,zeta:.6},slide:{omega:14,zeta:.75},drag:{omega:40,zeta:.999}},Me={smallUntil:72,smallReach:4,smallReachPerPx:.15,reach:3,reachPerPx:.04,reachMax:10,resistance:.55,follow:.18,followPerPx:5e-4,release:.5,releaseBounce:.42,stretch:.5,stretchPerSpeed:7e-5,stretchPerDrift:5e-5,smallStretchMax:.2,stretchMax:.12,driftIn:12,driftOut:10},Rt={on:!0,reach:1.2,reachMin:2,reachMax:6,light:.07,lightFade:1};function fn(o){return Math.min(Math.max(Rt.reach*o,Rt.reachMin),Math.max(Rt.reachMin,Rt.reachMax))}const Do=new WeakSet,gn=`[data-glass-tempo=quick]{--glass-swap-time:.25s;--glass-swap-ease:cubic-bezier(0.23,1,0.32,1);--glass-letter-time:.25s;--glass-letter-ease:cubic-bezier(0.23,1,0.32,1)}
[data-glass-tempo=default]{--glass-swap-time:.38s;--glass-swap-ease:cubic-bezier(.2,.8,.2,1);--glass-letter-time:.4s;--glass-letter-ease:ease-out}`;function Ra(o,e,l=.55){return e>0?Math.sign(o)*e*(1-1/(Math.abs(o)*l/e+1)):0}const $e=(o,e,l)=>o+(e-o)*l,q=(o,e=0,l=1)=>Math.max(e,Math.min(l,o)),yo=(o,e,l)=>{const d=q((l-o)/(e-o));return d*d*(3-2*d)},mn=(o,e,l)=>[$e(o[0],e[0],l),$e(o[1],e[1],l),$e(o[2],e[2],l)],pn=o=>!!o&&o!=="transparent"&&!/rgba\(.*,\s*0\)$/.test(o)&&!/\/\s*0\)$/.test(o);function wn(o){for(let e=o;e;e=e.parentElement){const l=getComputedStyle(e).backgroundColor;if(pn(l))return l}return getComputedStyle(document.documentElement).colorScheme.includes("dark")?"black":"white"}const xn=120,Ba=["uDrops[0]","uDrops[1]","uDrops[2]","uDrops[3]"],bn=`#version 300 es
in vec2 a;
void main() { gl_Position = vec4(a, 0.0, 1.0); }
`,vn=`#version 300 es
precision highp float;
uniform sampler2D uWas, uNext;
uniform vec4 uMix;
out vec4 o;
void main() {
  vec2 st = gl_FragCoord.xy / vec2(textureSize(uNext, 0)) + uMix.xy;
  o = mix(textureLod(uWas, st, 0.0), texelFetch(uNext, ivec2(gl_FragCoord.xy), 0), uMix.z);
}
`,yn=`#version 300 es
precision highp float;
uniform vec2 uSize, uCenter, uHalf, uLightDir;
uniform float uUnit, uDevicePx, uRadius, uBevel, uBodyX, uBand, uFieldRadius;
// The body's four corners, where they differ (GlassLens.corners): top left, top right, bottom
// right, bottom left. uCorners is their radius, uFieldCorners the radius the bend follows at each
// (as uRadius and uFieldRadius, which all four equal on every other glass).
uniform vec4 uCorners, uFieldCorners;
uniform vec3 uDrop;
// More droplets (GlassLens.droplets), four at most: centre, radius, bridge softness.
uniform vec4 uDrops[4];
uniform float uDropCount;
uniform vec4 uBlob;
uniform vec2 uBlobShape, uBlobNeck, uBlobFade;
uniform float uRim, uCaustic, uInner, uTopRefl, uTopBase, uRimWidth, uFresnel;
uniform float uShadow, uShadowSoft, uShadowOffset, uShadowFlush;
uniform float uLightMix, uEdgeClear;
uniform vec3 uSurface, uColor, uBorder;
uniform float uBorderWidth, uBorderAlpha;
// An outline (GlassLens.outline): its colour and opacity, and its width.
uniform vec4 uOutline;
uniform float uOutlineWidth;
uniform sampler2D uBack, uFront;
uniform float uTextured, uRefract, uMag, uDisp, uBlurCenter, uBlurEdge, uBlurShift, uFrost, uFrostBlur, uFrostMix;
uniform float uFrostEdge, uSaturation, uBendCurve, uEdgeBand;
uniform vec2 uRadial;
uniform vec4 uBezel;
uniform float uBezelShine;
uniform vec4 uGlow;
uniform vec2 uGlowHalo;
uniform float uGlowBlob;
uniform vec4 uLight;
uniform vec4 uBlobMat;
uniform vec4 uBlobLine;
uniform vec4 uBlobLook;
// The frost of large glass, worked out beforehand at a fraction of the size (FROST_PASS in the
// engine). uFrostPass.x: 0 = no such picture, the frost is worked out here as ever; 1 = this draw
// is that picture; 2 = this draw reads it. Then how many pixels one of its texels covers each
// way, and 1 / (that x the picture's size), to find a pixel in it.
uniform sampler2D uFrostPic;
uniform vec4 uFrostPass;
// How many halvings smaller the picture of the page was painted (BACK_SKIP in the engine): its
// mip levels are read that many lower.
uniform float uBackSkip;
uniform float uCssPx;
uniform sampler2D uAround;
uniform vec4 uAroundBox;
uniform float uAroundScale, uReach;
uniform vec4 uMirror, uSeen;
uniform vec2 uBounce;
uniform float uFall, uSoft;
uniform vec2 uUnder;
// The glass this one melts into (COHESION), up to four, in this glass's design units. uNear: centre
// (from the lens centre) and half size. uNearShape: corner radius, the radius its bend follows (as
// uFieldRadius), the bridge's softness, bevel. What the two share across the bridge: uNearTint
// (tint colour and how much of it covers clear glass, or the colour of tinted glass), uNearLine
// (rim line colour and opacity), uNearLook (bend, 1 = clear, rim line width, cursor light angle),
// uNearShade (shadow, its softness and offset, its design unit in this glass's), uNearMirror (as
// uMirror.z, uReach and uSoft, and how much it mirrors, × this glass's) and the light of a press,
// uNearGlow and uNearLight (as uGlow and uLight).
// uNearPair: 1 = that glass's canvas lies over this one's; how joined the two are (0 = apart, 1 =
// the bridge between them has some body: the light of a press on either fills both).
uniform float uNearCount;
uniform vec4 uNear[4], uNearShape[4], uNearTint[4], uNearLine[4], uNearLook[4], uNearShade[4], uNearMirror[4], uNearGlow[4], uNearLight[4];
uniform vec2 uNearPair[4];
// How far the light of a press runs into the glass it reaches before it has faded (× its half height).
uniform float uNearFade;
out vec4 outColor;

// design units -> texture uv (textures are uploaded flipped: top row at v = 1)
vec2 toUv(vec2 d) {
  vec2 q = d * uUnit;
  return clamp(vec2(q.x / uSize.x, 1.0 - q.y / uSize.y), vec2(0.0005), vec2(0.9995));
}
vec3 backdrop(vec2 st, float lod) {
  vec4 c = textureLod(uBack, st, max(lod - uBackSkip, 0.0));
  return c.rgb + (1.0 - c.a) * uSurface;
}
// What surrounds the glass (GlassLens.reflection), at a point of the canvas in design units and
// blurred over spread. Where the picture is empty, or there is none, it is the surface colour.
vec3 around(vec2 d, float spread) {
  vec2 st = clamp((d - uAroundBox.xy) / uAroundBox.zw, vec2(0.002), vec2(0.998));
  vec4 c = textureLod(uAround, vec2(st.x, 1.0 - st.y), log2(max(spread * uAroundScale, 1.0)));
  return c.rgb + (1.0 - c.a) * uSurface;
}
// Frosted glass: the backdrop under a gaussian blur of deviation sigma (design units),
// gathered from 32 taps on a golden-angle spiral out to 2.5 deviations. Each tap reads a
// mip about as wide as the gap between taps, so the frost stays smooth while the backdrop moves.
vec3 frosted(vec2 p, float sigma) {
  float lod = max(log2(sigma * 0.8 * uUnit) - 0.5, 0.0);
  vec3 sum = vec3(0.0);
  float total = 0.0;
  for (int i = 0; i < 32; i++) {
    float f = float(i) + 0.5;
    float r = sqrt(f / 32.0) * 2.5 * sigma;
    float a = f * 2.39996323;
    float w = exp(-0.5 * r * r / (sigma * sigma));
    sum += backdrop(toUv(p + r * vec2(cos(a), sin(a))), lod) * w;
    total += w;
  }
  return sum / total;
}
// The sharp bend: the backdrop at p pushed by bend, its colours split slightly.
vec3 bent(vec2 p, vec2 bend, float split, float lod) {
  return vec3(
    backdrop(toUv(p + bend * (1.0 + split)), lod).r,
    backdrop(toUv(p + bend), lod).g,
    backdrop(toUv(p + bend * (1.0 - split)), lod).b);
}
float roundRect(vec2 p, vec2 b, float r) {
  vec2 q = abs(p) - b + r;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}
// The body: a rounded box with a radius of its own in each corner. (The four distances agree
// where the quadrants meet: away from a corner, a rounded box does not depend on its radius.)
float bodyRect(vec2 p, vec4 r) {
  return roundRect(p, uHalf, p.x < 0.0 ? (p.y < 0.0 ? r.x : r.w) : (p.y < 0.0 ? r.y : r.z));
}
float melt(float a, float b, float k) {
  float h = clamp(0.5 + 0.5 * (a - b) / k, 0.0, 1.0);
  return mix(a, b, h) - k * h * (1.0 - h);
}
// The glass shape: a pill body, smoothly unioned with a separating droplet.
float bodyShape(vec2 p) {
  float body = bodyRect(p - vec2(uBodyX, 0.0), uCorners);
  if (uDrop.y > 0.0) {
    float d = length(p - vec2(uDrop.x, 0.0)) - uDrop.y;
    float k = max(uDrop.z, 1e-3);
    float h = clamp(0.5 + 0.5 * (d - body) / k, 0.0, 1.0);
    body = mix(d, body, h) - k * h * (1.0 - h);
  }
  // A row of droplets: each melts into the body and the droplets before it, so they leave as a chain.
  for (int i = 0; i < 4; i++) {
    if (float(i) >= uDropCount) break;
    body = melt(length(p - uDrops[i].xy) - uDrops[i].z, body, max(uDrops[i].w, 1e-3));
  }
  return body;
}
// ...and with the optional second box (uBlobShape.y = its bridge softness, 0 = none).
float blobSoft(vec2 p) {
  float k = uBlobShape.y;
  if (uBlobNeck.y > 0.0) {
    float n = (p.x - uBlobNeck.x) / uBlobNeck.y;
    // A peaked falloff: as the softness drops, the bridge thins into a thread before it breaks.
    k *= exp(0.2 - sqrt(n * n + 0.04));
  }
  // On a small body the bridge belongs to the side that faces the second box: towards the far
  // edge the softness fades out (uBlobFade: how much, and how far in), or it raises a ridge there.
  if (uBlobFade.x > 0.0) {
    float back = smoothstep(-uHalf.y, -uHalf.y + 2.0 * uHalf.y * max(uBlobFade.y, 0.01), p.y * sign(uBlob.y));
    k *= mix(1.0, back, uBlobFade.x);
  }
  return max(k, 1e-3);
}
// The glass's own shape: the body, its droplet and its blob.
float selfShape(vec2 p) {
  float s = bodyShape(p);
  if (uBlobShape.y <= 0.0) return s;
  return melt(roundRect(p - uBlob.xy, uBlob.zw, uBlobShape.x), s, blobSoft(p));
}
// A glass this one melts into (COHESION): a rounded box.
float nearBox(int i, vec2 p) {
  return roundRect(p - uNear[i].xy, uNear[i].zw, uNearShape[i].x);
}
// The shape: its own, melted into every glass within reach.
float shape(vec2 p) {
  float s = selfShape(p);
  for (int i = 0; i < 4; i++) {
    if (float(i) >= uNearCount) break;
    s = melt(nearBox(i, p), s, max(uNearShape[i].z, 1e-3));
  }
  return s;
}
// What casts the drop shadow: the body alone once a blob has a glass of its own.
float caster(vec2 p) {
  return uBlobShape.y > 0.0 && uBlobLine.z > 0.5 ? bodyShape(p) : shape(p);
}
// The body with corners at least as round as the bend is deep (see uBand in main).
float field(vec2 p) {
  float f = bodyRect(p - vec2(uBodyX, 0.0), uFieldCorners);
  if (uBlobShape.y > 0.0) f = melt(roundRect(p - uBlob.xy, uBlob.zw, uBlobShape.x), f, blobSoft(p));
  for (int i = 0; i < 4; i++) {
    if (float(i) >= uNearCount) break;
    f = melt(roundRect(p - uNear[i].xy, uNear[i].zw, uNearShape[i].y), f, max(uNearShape[i].z, 1e-3));
  }
  return f;
}
// The reference darkens linear colour; on sRGB values the same factor is k^(1/2.2).
float dim(float k) { return pow(clamp(k, 0.0, 1.0), 1.0 / 2.2); }
vec3 dim(vec3 k) { return pow(clamp(k, 0.0, 1.0), vec3(1.0 / 2.2)); }
float height(vec2 p, float bevel) {
  float t = pow(clamp(-shape(p) / bevel, 0.0, 1.0), 1.0 / 1.4);
  return sqrt(1.0 - (1.0 - t) * (1.0 - t));
}
// Radial bend (the SVG card's): towards the centre, strongest at the rim, fading over the
// half size. uRadial is the full bend per axis (design units); uEdgeBand / 0.35 = bendDepth.
float radialRatio(float d) {
  return clamp(1.0 - abs(d) / (min(uHalf.x, uHalf.y) * uEdgeBand / 0.35), 0.0, 1.0);
}
// d = shape(q): the caller has it already.
vec2 radialBend(vec2 q, float d) {
  vec2 c = q - vec2(uBodyX, 0.0);
  float k = pow(radialRatio(d), uBendCurve) * smoothstep(1.5 * uCssPx, -0.5 * uCssPx, d);
  return -c / max(length(c), 1e-4) * k * uRadial;
}
// Frost after the bend: every tap is bent on its own, and taps outside the glass are left
// out (the SVG filter saw nothing beyond the card), so the rim keeps its colour.
vec3 frostedRadial(vec2 q, float dq, float sigma) {
  float lod = max(log2(sigma * 0.8 * uUnit) - 0.5, 0.0);
  vec3 sum = vec3(0.0);
  float total = 0.0;
  for (int i = 0; i < 32; i++) {
    float f = float(i) + 0.5;
    float r = sqrt(f / 32.0) * 2.5 * sigma;
    float a = f * 2.39996323;
    vec2 t = q + r * vec2(cos(a), sin(a));
    // One shape per tap: it masks the tap and bends it.
    float dt = shape(t);
    float w = exp(-0.5 * r * r / (sigma * sigma)) * step(dt, 0.0);
    sum += backdrop(toUv(uCenter + t + radialBend(t, dt)), lod) * w;
    total += w;
  }
  return total > 1e-4 ? sum / total : backdrop(toUv(uCenter + q + radialBend(q, dq)), lod);
}
// How much of the frost this deep in the glass is read from the picture (0 = worked out here).
// Within four of the picture's texels of the rim it is worked out in full: it changes too fast
// there for a smaller picture. The picture fades in over the inner half of that band.
float frostDeep(float d) {
  if (uFrostPass.x < 1.5) return 0.0;
  float band = 4.0 * uFrostPass.y * uDevicePx;
  return 1.0 - smoothstep(-band, -0.5 * band, d);
}
vec3 frostPicture() {
  return texture(uFrostPic, gl_FragCoord.xy * uFrostPass.zw).rgb;
}

void main() {
  // The frost's own pass draws one texel for every uFrostPass.y pixels each way, and a little
  // past the rim, so that a pixel on the rim finds its neighbours in the picture.
  bool pre = uFrostPass.x > 0.5 && uFrostPass.x < 1.5;
  vec2 fc = pre ? gl_FragCoord.xy * uFrostPass.y : gl_FragCoord.xy;
  float frostReach = pre ? 1.0 + 2.0 * uFrostPass.y * uDevicePx : 1.0;
  vec2 px = vec2(fc.x, uSize.y - fc.y);
  vec2 local = px / uUnit - uCenter;
  float dist = shape(local);

  // Melted into other glass (COHESION), both canvases draw one body: each its own side of the line
  // where the two glasses are as near (side: how much nearer the nearest neighbour is here). What
  // the look depends on is shared across the bridge: a neighbour takes r / (1 + Σ r) of it, none
  // deep in this glass, half on that line, all of it deep in its own glass. Both canvases work out
  // the same values on the line, so it does not show. Without neighbours, each is this glass's own.
  float side = -1.0;
  float share = 1.0;
  float mine = dist;
  float nearTotal = 1.0;
  float nearT[4] = float[4](0.0, 0.0, 0.0, 0.0);
  float nearD[4] = float[4](0.0, 0.0, 0.0, 0.0);
  float scale = 1.0;
  float bevel = uBevel;
  float refract = uRefract;
  float blurShift = uBlurShift;
  float shadowAmount = uShadow;
  float shadowSoft = uShadowSoft;
  float shadowOffset = uShadowOffset;
  float ny = local.y / uHalf.y;
  float nx = (local.x - uBodyX) / uHalf.x;
  float ly = local.y;
  vec2 lightDir = uLightDir;
  vec3 lineColor = uBorder;
  float lineAlpha = step(1e-4, uBorderWidth) * uBorderAlpha;
  float lineWidth = uBorderWidth;
  vec3 mirrorShape = vec3(uMirror.z, uReach, uSoft);
  float glowNear = 0.0;
  float lightNear = 0.0;
  float ownLight = 1.0;
  if (uNearCount > 0.0) {
    mine = selfShape(local);
    float nearest = 1e9;
    float sumScale = 1.0;
    float sumBevel = uBevel;
    float sumRefract = uRefract;
    vec3 sumShadow = vec3(uShadow, uShadowSoft, uShadowOffset);
    vec3 sumPlace = vec3(ny, nx, ly);
    vec2 sumDir = uLightDir;
    vec3 sumLine = uBorder * lineAlpha;
    float sumAlpha = lineAlpha;
    float sumWidth = uBorderWidth * lineAlpha;
    vec3 sumMirror = mirrorShape;
    float apartAll = 0.0;
    float glowJoined = 0.0;
    float lightJoined = 0.0;
    for (int i = 0; i < 4; i++) {
      if (float(i) >= uNearCount) break;
      float d = nearBox(i, local);
      nearD[i] = d;
      nearest = min(nearest, d);
      // How far this point has gone over to the neighbour: 0 to 1 across the bridge's softness.
      float t = clamp(0.5 + (mine - d) / max(uNearShape[i].z, 1e-3), 0.0, 1.0);
      nearT[i] = t;
      float r = t / max(1.0 - t, 1e-4);
      nearTotal += r;
      vec4 n = uNear[i];
      sumScale += r * uNearShade[i].w;
      sumBevel += r * uNearShape[i].w;
      sumRefract += r * uNearLook[i].x;
      sumShadow += r * uNearShade[i].xyz;
      sumPlace += r * vec3((local.y - n.y) / n.w, (local.x - n.x) / n.z, local.y - n.y);
      sumDir += r * vec2(cos(uNearLook[i].w), sin(uNearLook[i].w));
      float a = uNearLine[i].w;
      sumLine += r * a * uNearLine[i].rgb;
      sumAlpha += r * a;
      sumWidth += r * a * uNearLook[i].z;
      sumMirror += r * uNearMirror[i].xyz;
      // The light of a press on either glass: shared like the rest while they are apart, and all of
      // it everywhere once they are joined, so it runs on through the whole body.
      // ...fading as it goes deeper into this glass from the line between them, as a reflection would.
      float join = uNearPair[i].y * exp(-max(d - mine, 0.0) / max(uHalf.y * uNearFade, 0.5));
      float apart = r * (1.0 - join);
      apartAll += apart;
      vec2 gd = (local - uNearGlow[i].xy) / max(uNearGlow[i].z, 1.0);
      float glow = uNearGlow[i].w * exp(-dot(gd, gd));
      float light = uNearLight[i].w * max(1.0 - length(local - uNearLight[i].xy) / max(uNearLight[i].z, 1e-3), 0.0);
      glowNear += apart * glow;
      lightNear += apart * light;
      glowJoined += join * glow;
      lightJoined += join * light;
    }
    side = mine - nearest;
    share = clamp(0.5 - side / (4.0 * uDevicePx), 0.0, 1.0);
    // Lengths built into the look (in design units) follow the shared design unit.
    scale = sumScale / nearTotal;
    bevel = sumBevel / nearTotal;
    refract = sumRefract / nearTotal;
    blurShift = uBlurShift + log2(max(scale, 1e-3));
    shadowAmount = sumShadow.x / nearTotal;
    shadowSoft = sumShadow.y / nearTotal;
    shadowOffset = sumShadow.z / nearTotal;
    ny = sumPlace.x / nearTotal;
    nx = sumPlace.y / nearTotal;
    ly = sumPlace.z / nearTotal;
    if (dot(sumDir, sumDir) > 1e-6) lightDir = normalize(sumDir);
    lineAlpha = sumAlpha / nearTotal;
    if (sumAlpha > 1e-4) {
      lineColor = sumLine / sumAlpha;
      lineWidth = sumWidth / sumAlpha;
    }
    mirrorShape = sumMirror / nearTotal;
    glowNear = glowNear / nearTotal + glowJoined;
    lightNear = lightNear / nearTotal + lightJoined;
    ownLight = 1.0 - apartAll / nearTotal;
  }

  // Drop shadow: tight + ambient, kept near the glass, faded before the canvas edge.
  float vFade = smoothstep(-0.1, 0.9, ny) * 0.92 + 0.08;
  // (uShadowFlush: the shadow is whole from the edge on, with no lighter band between it and the glass.)
  float outside = mix(smoothstep(-4.0 * scale, 14.0 * scale, dist), 1.0, uShadowFlush);
  float near = 1.0 - smoothstep(-6.0 * scale, shadowSoft, caster(local - vec2(0.0, shadowOffset)));
  float far = 1.0 - smoothstep(-10.0 * scale, shadowSoft * 1.5, caster(local - vec2(0.0, shadowOffset * 1.6)));
  float border = min(min(px.x, px.y), min(uSize.x - px.x, uSize.y - px.y));
  float sh = clamp((near + far) * shadowAmount * vFade * outside, 0.0, 0.85) * smoothstep(0.0, 14.0, border);
  // One glass over the other, the upper one's shadow falls across the line between the two, onto
  // the lower one's side, and the shared place (ny) there says "above my middle: no shadow": the
  // shadow would stop at the line. So stacked glasses each cast their own shadow whole, on both
  // sides of the line, as two that have not melted do (see share below). stacked: 0 for glasses
  // side by side, where nothing of this is done, to 1 for one right over the other.
  float stacked = 0.0;
  if (uNearCount > 0.0) {
    for (int i = 0; i < 4; i++) {
      if (float(i) >= uNearCount) break;
      vec4 n = uNear[i];
      float gapX = abs(n.x - uBodyX) - uHalf.x - n.z;
      float gapY = abs(n.y) - uHalf.y - n.w;
      stacked = max(stacked, smoothstep(0.0, 1.0, (gapY - gapX) / max(min(uHalf.y, n.w), 1e-3)));
    }
    if (stacked > 0.0) {
      bool alone = uBlobShape.y > 0.0 && uBlobLine.z > 0.5;
      vec2 nearAt = local - vec2(0.0, uShadowOffset);
      vec2 farAt = local - vec2(0.0, uShadowOffset * 1.6);
      float ownNear = 1.0 - smoothstep(-6.0, uShadowSoft, alone ? bodyShape(nearAt) : selfShape(nearAt));
      float ownFar = 1.0 - smoothstep(-10.0, uShadowSoft * 1.5, alone ? bodyShape(farAt) : selfShape(farAt));
      float ownFade = smoothstep(-0.1, 0.9, local.y / uHalf.y) * 0.92 + 0.08;
      float ownOutside = mix(smoothstep(-4.0, 14.0, mine), 1.0, uShadowFlush);
      float own = clamp((ownNear + ownFar) * uShadow * ownFade * ownOutside, 0.0, 0.85) * smoothstep(0.0, 14.0, border);
      sh = mix(sh, own, stacked);
    }
  }
  vec4 outsideCol = vec4(0.0, 0.0, 0.0, 1.0 - dim(1.0 - sh));

  // Glow (see below): its strength here. It stays inside the glass unless a halo is asked for
  // (uGlowHalo: 1 = around the body, 2 = around the blob; and how much).
  float glowAt = 0.0;
  if (uGlow.w > 0.0) {
    vec2 gd = (local - uGlow.xy) / max(uGlow.z, 1.0);
    glowAt = uGlow.w * exp(-dot(gd, gd));
    if (uGlowHalo.x > 0.5) {
      // Past that edge it brightens the page the same way: the page's own colour at its
      // brightest, laid over just thick enough to lift the surface colour to L^(1 / (1 + halo)).
      float edgeDist = uGlowHalo.x > 1.5 ? roundRect(local - uBlob.xy, uBlob.zw, uBlobShape.x) : bodyRect(local - vec2(uBodyX, 0.0), uCorners);
      float halo = glowAt * uGlowHalo.y * exp(-max(edgeDist, 0.0) / 28.0) * smoothstep(0.0, 14.0, border);
      float pageL = max(dot(uSurface, vec3(0.2126, 0.7152, 0.0722)), 1e-4);
      float pageMax = max(max(uSurface.r, uSurface.g), uSurface.b);
      float cover = clamp((pow(pageL, 1.0 / (1.0 + halo)) / pageL - 1.0) * pageMax / max(1.0 - pageMax, 1e-3), 0.0, 1.0);
      outsideCol = vec4(uSurface / max(pageMax, 1e-3) * cover, cover + outsideCol.a * (1.0 - cover));
    }
  }

  // Outside the glass the shadow (and the halo) is the whole pixel: about half of every canvas
  // stops here, before the bevel, the bend and the light are worked out.
  float aa = max(fwidth(dist), 1e-4);
  float mask = 1.0 - smoothstep(-aa, aa, dist);
  // Past the line, the neighbour's own canvas draws the body: here only this glass's share of the
  // shadow the two cast together. Along the line the two canvases cross-fade over a few px: the
  // one beneath draws its glass a little past the line, and the one above fades in over it, so
  // what little the two pictures differ by (each blurs its own picture of the page) does not show
  // as a line. cover: how much of the glass this canvas draws here.
  float cover = 1.0;
  if (uNearCount > 0.0) {
    // (Stacked, each casts its own shadow on both sides: see stacked above.)
    outsideCol *= stacked > 0.0 ? mix(share, 1.0, stacked) : share;
    float fade = 4.0 * uCssPx;
    for (int i = 0; i < 4; i++) {
      if (float(i) >= uNearCount) break;
      float s = mine - nearD[i];
      if (uNearPair[i].x > 0.5) cover *= step(s, fade + 2.0 * uDevicePx);
      else cover *= smoothstep(fade, -fade, s);
    }
    if (cover <= 0.0 && !pre) {
      outColor = outsideCol * (1.0 - mask);
      return;
    }
  }
  if (mask <= 0.0 && !pre) {
    outColor = outsideCol;
    return;
  }

  // The lighting belongs to the body. A melted blob takes none of it (no reflection, inner
  // shading, rim light or caustic): its face stays flat, and the light fades out where it begins.
  float lit = 1.0;
  if (uBlobShape.y > 0.0) lit = 1.0 - smoothstep(-2.0, 8.0, bodyRect(local - vec2(uBodyX, 0.0), uCorners));
  // A blob with a glass of its own: its tint, frost and bend take over where the light leaves.
  float own = (1.0 - lit) * uBlobLine.z;
  float frostCover = mix(uFrost, uBlobMat.x, own);
  float frostBlur = mix(uFrostBlur, uBlobMat.y, own);
  float bendCurve = mix(uBendCurve, uBlobMat.z, own);
  float edgeBand = mix(uEdgeBand, uBlobMat.w, own);

  // Surface normal from the bevel height field.
  float e = 1.25 * scale;
  float h = height(local, bevel);
  vec2 grad = vec2(height(local + vec2(e, 0.0), bevel) - h, height(local + vec2(0.0, e), bevel) - h) / e;
  vec3 normal = normalize(vec3(-grad * 42.0 * scale, 1.0));
  float depth = clamp(1.0 - h, 0.0, 1.0);
  float edge = 1.0 - smoothstep(0.0, bevel * edgeBand, -dist);
  vec2 dir = normalize(vec2(shape(local + vec2(e, 0.0)) - dist, shape(local + vec2(0.0, e)) - dist) + 1e-6);

  vec3 glass;
  if (uTextured > 0.5 && uBezel.x > 0.0) {
    // Bezel bend (Glisse's optics, MIT). uBezel: the bevel's width, the pull at the very edge
    // (design units), the zoom, and how far apart the colours are read along the pull.
    // The way in from the rim turns smoothly round each corner: that of a shape whose corners
    // are at least as round as the bevel is wide (the field; see uFieldRadius).
    float fd = field(local);
    vec2 way = normalize(vec2(field(local + vec2(e, 0.0)) - fd, field(local + vec2(0.0, e)) - fd) + 1e-6);
    float x = clamp(-dist / uBezel.x, 0.0, 1.0);
    float pull = uBezel.y * (1.0 - sqrt((2.0 - x) * x));
    vec2 middle = uCenter + vec2(uBodyX, 0.0);
    vec2 base = middle + (local - vec2(uBodyX, 0.0)) / uBezel.z - way * pull;
    vec2 spread = way * pull * uBezel.w;
    // (Read apart by under a fifth of a device px, the colours are one reading.)
    bool split = dot(spread, spread) * uUnit * uUnit >= 0.04;
    if (frostBlur > 0.0 && dist < frostReach) {
      // Frosted: each colour gathers its own patch, where the weight of its readings lies.
      // (Deep in large glass it is read from the frost's own picture, as on every other bend.)
      float deep = frostDeep(dist);
      vec3 frost = deep > 0.0 ? frostPicture() : vec3(0.0);
      if (deep < 1.0) {
        vec3 here = split
          ? vec3(frosted(base + spread * 0.7778, frostBlur).r, frosted(base, frostBlur).g, frosted(base - spread * 0.7778, frostBlur).b)
          : frosted(base, frostBlur);
        frost = mix(here, frost, deep);
      }
      if (pre) {
        outColor = vec4(frost, 1.0);
        return;
      }
      glass = frost;
    } else if (split) {
      // Seven readings along the bend: red weighted to the far end, blue to the near, green
      // between, each as soft as the readings are apart, so the colours run into each other.
      float wide = max(log2(max(length(spread) * uUnit / 3.0, 1.0)), 0.0);
      vec3 a = backdrop(toUv(base + spread), wide);
      vec3 b = backdrop(toUv(base + spread * 0.6667), wide);
      vec3 c = backdrop(toUv(base + spread * 0.3333), wide);
      vec3 d = backdrop(toUv(base), wide);
      vec3 f = backdrop(toUv(base - spread * 0.3333), wide);
      vec3 g = backdrop(toUv(base - spread * 0.6667), wide);
      vec3 k = backdrop(toUv(base - spread), wide);
      glass = vec3(
        (a.r + b.r * 0.6667 + c.r * 0.3333) * 0.5,
        (b.g * 0.3333 + c.g * 0.6667 + d.g + f.g * 0.6667 + g.g * 0.3333) / 3.0,
        (f.b * 0.3333 + g.b * 0.6667 + k.b) * 0.5);
    } else {
      glass = backdrop(toUv(base), 0.0);
    }
    if (uSaturation != 1.0) glass = max(mix(vec3(dot(glass, vec3(0.2126, 0.7152, 0.0722))), glass, uSaturation), 0.0);
  } else if (uTextured > 0.5 && (uRadial.x > 0.0 || uRadial.y > 0.0)) {
    // Radial bend, then frost: the old SVG card's rim.
    float ratio = radialRatio(dist);
    float sharpLod = max(uBlurShift, 0.0);
    if (uFrostBlur > 0.0 && dist < frostReach) {
      float deep = frostDeep(dist);
      vec3 frost = deep > 0.0 ? frostPicture() : vec3(0.0);
      if (deep < 1.0) frost = mix(frostedRadial(local, dist, uFrostBlur * mix(1.0, uFrostEdge, pow(ratio, 1.3))), frost, deep);
      if (pre) {
        outColor = vec4(frost, 1.0);
        return;
      }
      glass = uFrostMix < 1.0 ? mix(bent(uCenter + local, radialBend(local, dist), uDisp * 0.35, sharpLod), frost, uFrostMix) : frost;
    } else {
      glass = bent(uCenter + local, radialBend(local, dist), uDisp * 0.35, sharpLod);
    }
    if (uSaturation != 1.0) glass = max(mix(vec3(dot(glass, vec3(0.2126, 0.7152, 0.0722))), glass, uSaturation), 0.0);
  } else if (uTextured > 0.5) {
    // Refraction: magnify the middle, bend inwards at the rim, split colours slightly.
    // A lens with square corners (uBand > 0) bends deeper than its corner radius. The
    // bend then follows a shape whose corners are at least that round: on the real
    // shape its direction would break along the diagonals. Mask and light keep the real shape.
    float bendEdge = edge;
    vec2 bendDir = dir;
    if (uBand > 0.0) {
      float fd = field(local);
      bendDir = normalize(vec2(field(local + vec2(e, 0.0)) - fd, field(local + vec2(0.0, e)) - fd) + 1e-6);
      bendEdge = 1.0 - smoothstep(0.0, uBand, -fd);
    }
    vec2 magnified = local / (uMag * h + 1.0);
    vec2 bend = -bendDir * refract * pow(bendEdge, bendCurve);
    float split = uDisp * 0.35 * (1.0 - own);
    float lod = max(mix(uBlurCenter, uBlurEdge, pow(bendEdge, 1.3)) + blurShift, 0.0);
    vec2 at = uCenter + magnified;
    if (frostBlur > 0.0 && dist < frostReach) {
      // Frosted (inside the glass only: outside, nothing of it shows). The frost hides the
      // colour split, so one bent point is enough; uFrostMix lets the sharp bend show through.
      float deep = frostDeep(dist);
      vec3 frost = deep > 0.0 ? frostPicture() : vec3(0.0);
      if (deep < 1.0) frost = mix(frosted(at + bend, frostBlur * mix(1.0, uFrostEdge, pow(bendEdge, 1.3))), frost, deep);
      if (pre) {
        outColor = vec4(frost, 1.0);
        return;
      }
      glass = uFrostMix < 1.0 ? mix(bent(at, bend, split, lod), frost, uFrostMix) : frost;
    } else {
      glass = bent(at, bend, split, lod);
    }
    // Vibrancy: what shows through, more (or less) saturated; a blob's own glass has its own.
    float vivid = mix(uSaturation, uBlobLook.w, own);
    if (vivid != 1.0) glass = max(mix(vec3(dot(glass, vec3(0.2126, 0.7152, 0.0722))), glass, vivid), 0.0);
  } else {
    // Tinted glass: its own colour in the middle, thinning towards the rim.
    glass = mix(uSurface, uColor, 1.0 - edge * uEdgeClear);
  }

  // (The frost's own pass ends here: where there is no frost, its picture is empty.)
  if (pre) {
    outColor = vec4(0.0);
    return;
  }

  // Top reflection.
  float top = ((1.0 - smoothstep(-0.05, 0.75, ny)) * (1.0 - nx * 0.12) * uTopRefl * 0.6 + uTopBase) * lit;
  vec3 topDim = dim(1.0 - vec3(1.0, 1.0, 0.72) * top);
  glass *= topDim;
  vec3 seenThrough = glass;

  // Frosted resting state: a still lens is the flat highlight colour.
  glass = mix(glass, mix(uColor, uBlobLook.rgb, own), frostCover * step(0.5, uTextured));
  // Melted into a neighbour (COHESION), the glass turns into that one's tint or colour across the
  // bridge. Clear glass beside tinted turns all the way by the line, for the tinted side cannot
  // draw what lies behind: that one keeps its own look, and the clear side meets it there.
  float mirrorShare = 1.0;
  if (uNearCount > 0.0) {
    vec3 sumLook = glass;
    float sumW = 1.0;
    float sumMirrors = 1.0;
    for (int i = 0; i < 4; i++) {
      if (float(i) >= uNearCount) break;
      bool clearNear = uNearLook[i].y > 0.5;
      float t = clearNear == (uTextured > 0.5) ? nearT[i] : (clearNear ? 0.0 : min(1.0, 2.0 * nearT[i]));
      float w = t / max(1.0 - t, 1e-4);
      vec3 look = clearNear ? mix(seenThrough, uNearTint[i].rgb, uNearTint[i].a) : mix(uSurface, uNearTint[i].rgb, 1.0 - edge * uEdgeClear) * topDim;
      sumLook += w * look;
      sumW += w;
      sumMirrors += w * uNearMirror[i].w;
    }
    glass = sumLook / sumW;
    // What it mirrors is shared the same way: towards tinted glass, which mirrors nothing, it fades
    // out. Each canvas mirrors its own picture of the surroundings, so the mirror fades out across
    // the bridge too, to nothing on the line: the middle of one body mirrors nothing anyway.
    mirrorShare = sumMirrors / sumW;
    for (int i = 0; i < 4; i++) {
      if (float(i) >= uNearCount) break;
      mirrorShare *= 1.0 - 4.0 * nearT[i] * (1.0 - nearT[i]);
    }
  }

  // Inner shading: just inside the rim, a wide band on the left, a deep ring.
  float up = clamp(-dir.y, 0.0, 1.0);
  float right = clamp(dir.x, 0.0, 1.0);
  float left = clamp(-dir.x, 0.0, 1.0);
  float down = clamp(dir.y, 0.0, 1.0);
  float inner = uInner * lit;
  float innerBand = smoothstep(bevel * -0.19, bevel * -0.024, dist);
  glass *= dim(1.0 - innerBand * (up + left * 0.6 + right * 0.3 + down * 0.15) * inner * 2.2);
  float deepBand = smoothstep(bevel * -0.73, bevel * -0.13, dist);
  glass *= dim(1.0 - deepBand * left * inner * 2.0);
  float hx = (dist + bevel * 0.45) / (bevel * 0.26);
  float ring = exp(-hx * hx);
  glass *= dim(1.0 - ring * (right * 0.9 + up * 0.5 + left * 0.4 + down * 0.3) * inner * 1.5);

  // Rim light + fresnel; leans a little towards the cursor when there is one.
  float fresnel = pow(clamp(1.0 - normal.z, 0.0, 1.0), 6.0);
  float rimW = max(uDevicePx * 1.1, scale) * uRimWidth;
  float rimLine = 1.0 - smoothstep(0.0, rimW * 1.6, abs(dist + rimW * 1.8));
  float fall = exp(-(ly / (30.0 * scale)) * (ly / (30.0 * scale)));
  float studio = right * right * fall * 0.9 + down * down * 0.2 + left * left * 0.55;
  float lightCos = dot(dir, lightDir);
  float facing = clamp(lightCos, 0.0, 1.0);
  float away = clamp(-lightCos, 0.0, 1.0);
  float aimed = facing * facing * 0.9 + away * away * 0.55;
  float lean = uLightMix * 0.4;
  float rimDir = mix(studio, aimed, lean);
  float front = mix(right, facing, lean);
  float back = mix(left, away, lean);
  // What this point of the glass mirrors. The bevel is a curved mirror: its very edge looks far
  // out, the way the rim faces there, and the look shortens with depth, down to nothing at the
  // band's inner end (uMirror.z). So a neighbour's picture is squeezed into the rim, deepest
  // where it is nearest and thinner as the rim turns away from it: a crescent on a round glass,
  // on a pill a band that tapers round the ends. Each point gathers a soft patch of the
  // surroundings (uSoft wide) at three places along its look, so the picture has no hard edge.
  // What the glass lies on is gathered the same way on the rim's inner side, as far in as the
  // look goes out (no further than the glass's shorter half): the mirror shows what differs from
  // that, so a picture the glass lies on is not taken for a neighbour. It counts once it differs
  // from the page's surface by more than a neighbour's colour can reach in through those soft
  // patches (uUnder: from where, and where in full): on a plain page it is the surface itself.
  float into = clamp(-dist / mirrorShape.x, 0.0, 1.0);
  float look = mirrorShape.y * (1.0 - into);
  vec2 rimAt = uCenter + local - dir * dist;
  vec2 across = vec2(-dir.y, dir.x) * mirrorShape.z * 0.7;
  bool mirrors = uMirror.x + uMirror.y > 0.0 && into < 1.0;
  float inside = min(uHalf.x, uHalf.y);
  vec3 seen = vec3(0.0);
  vec3 under = mirrors ? vec3(0.0) : uSurface;
  for (int i = 0; i < 3; i++) {
    float ahead = look * (0.4 + 0.3 * float(i));
    vec2 at = rimAt + dir * ahead;
    seen += (around(at, mirrorShape.z) * 0.4 + around(at + across, mirrorShape.z) * 0.3 + around(at - across, mirrorShape.z) * 0.3) * uSeen[i];
    if (mirrors) {
      vec2 below = rimAt - dir * min(ahead, inside);
      under += (around(below, mirrorShape.z) * 0.4 + around(below + across, mirrorShape.z) * 0.3 + around(below - across, mirrorShape.z) * 0.3) * uSeen[i];
    }
  }
  vec3 lies = abs(under - uSurface);
  under = mix(uSurface, under, smoothstep(uUnder.x, uUnder.y, max(max(lies.r, lies.g), lies.b)));
  // The light is white where it lands; the far side and the bottom are lit by what bounces back
  // from the surroundings, and take their colour (white from anything dark or grey).
  float seenMax = max(max(seen.r, seen.g), seen.b);
  vec3 bounce = mix(vec3(1.0), seen / max(seenMax, 1e-3), smoothstep(0.08, 0.5, seenMax) * uBounce.y);
  vec3 rimCol = mix(vec3(1.0), bounce, down * 0.6);
  rimCol = mix(rimCol, bounce * uBounce.x, back * 0.85);
  glass += rimCol * (rimLine * rimDir * uRim + fresnel * front * uFresnel * step(0.001, uRim)) * lit;

  // Reflection: the rim mirrors what differs from what the glass lies on (the page's surface, or
  // the picture under it). A neighbour of another colour shows on the rim that faces it; a darker
  // one dims it a little. What lies under the glass itself shows through it and is mirrored
  // nowhere: the tint covers the glass to its edge.
  // (uMirror: on the line, in the band inside it, that band's depth, the dimming. uSeen.w: the gain.)
  // much: how far what is seen differs from what is under; hue: that difference at full strength.
  vec3 differs = (seen - under) * uSeen.w;
  float much = max(max(abs(differs.r), abs(differs.g)), abs(differs.b));
  vec3 hue = differs / max(much, 1e-4);
  much = min(much, 1.0);
  // On the rim it is the rim light's own line, no thicker; the band begins inside that line.
  float band = pow(1.0 - into, uFall) * uMirror.y * smoothstep(0.0, rimW * 1.8, -dist);
  float mirror = min(lit * max(rimLine * uMirror.x, band), 1.0) * much * mirrorShare;
  // What it lacks of the colour under the glass is taken out of the glass; then the glass is
  // lifted towards the neighbour's colour: dark glass mirrors it on any page.
  glass *= 1.0 - max(-hue, 0.0) * mirror * uMirror.w;
  glass += max(clamp(under + hue, 0.0, 1.0) - glass, 0.0) * mirror;

  // Glow: light let in at one point, fading smoothly with distance. It brightens whatever glass
  // is near, evenly from the middle to the rim, a melted blob included (the halo is above),
  // unless the light is kept to the body (uGlowBlob: how much of it the blob takes).
  // Melted, the light of a press on a neighbour runs on into this side of the bridge.
  float glassL = max(dot(glass, vec3(0.2126, 0.7152, 0.0722)), 1e-4);
  float glowHere = glowAt * mix(uGlowBlob, 1.0, lit);
  if (uNearCount > 0.0) glowHere = glowHere * ownLight + glowNear;
  glass *= pow(glassL, 1.0 / (1.0 + glowHere)) / glassL;

  // Pointer light (LIGHT): white laid over the glass, strongest where the press landed and falling
  // off evenly to nothing at its radius. (uLight: its centre, its radius, how white.)
  float white = uLight.w > 0.0 ? uLight.w * max(1.0 - length(local - uLight.xy) / max(uLight.z, 1e-3), 0.0) : 0.0;
  if (uNearCount > 0.0) white = white * ownLight + lightNear;
  if (white > 0.0) glass = mix(glass, vec3(1.0), min(white, 1.0));

  // Caustic: warm light gathering inside the bottom edge.
  glass += vec3(1.0, 0.92, 0.86) * smoothstep(0.72, 0.98, depth) * down * uCaustic * lit;

  // Bordered body (outline buttons): a flat line just inside the edge.
  glass = mix(glass, lineColor, smoothstep(-lineWidth - aa, -lineWidth + aa, dist) * lineAlpha);
  // An outline on the very edge, over that line: what is left of the line shows just inside it.
  if (uOutlineWidth > 0.0) glass = mix(glass, uOutline.rgb, smoothstep(-uOutlineWidth - aa, -uOutlineWidth + aa, dist) * uOutline.a);
  // The light on a bezel's rim (Glisse's, as iOS draws it): a line brightest at the very edge
  // and gone 1.22px in, slightly bowed. A light from the upper left lights the left side and the
  // top, its echo the right side and the bottom; it fades out over the corners between and is a
  // little wider on the two it faces.
  if (uBezelShine > 0.0) {
    float toLight = abs(dir.x + dir.y);
    float along = max(-dist, 0.0) / (1.22 * uCssPx * sqrt(max(1.0, toLight)));
    if (along < 1.0) glass = mix(glass, vec3(1.0), uBezelShine * pow(min(1.0, toLight), 1.5) * (1.0 - pow(along, 1.5)));
  }
  // ...and the line of a blob with its own glass, in its own shade.
  glass = mix(glass, vec3(uBlobLine.w), smoothstep(-uBlobLine.x - aa, -uBlobLine.x + aa, dist) * uBlobLine.y * own);
  vec4 col = mix(outsideCol, vec4(clamp(glass, 0.0, 1.0), 1.0), mask * cover);
  // Front layer (selected labels) sits on the frosted pill and fades as the lens clears.
  vec4 fg = texture(uFront, gl_FragCoord.xy / uSize) * mask * cover * uFrost * step(0.5, uTextured);
  outColor = fg + col * (1.0 - fg.a);
}
`;function Mn(){const o=document.createElement("canvas"),e=o.getContext("webgl2",{alpha:!0,premultipliedAlpha:!0,antialias:!1});if(!e)return null;const l=(t,a)=>{const s=e.createShader(t);return s?(e.shaderSource(s,a),e.compileShader(s),s):null},d=l(e.VERTEX_SHADER,bn),c=l(e.FRAGMENT_SHADER,yn),i=e.createProgram();if(!d||!c||!i)return null;if(e.attachShader(i,d),e.attachShader(i,c),e.linkProgram(i),!e.getProgramParameter(i,e.LINK_STATUS)){for(const t of[d,c])e.getShaderParameter(t,e.COMPILE_STATUS)||console.warn("[liquid-glass] shader failed to compile",e.getShaderInfoLog(t));return null}e.useProgram(i),e.bindBuffer(e.ARRAY_BUFFER,e.createBuffer()),e.bufferData(e.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),e.STATIC_DRAW);const S=e.getAttribLocation(i,"a");e.enableVertexAttribArray(S),e.vertexAttribPointer(S,2,e.FLOAT,!1,0,0);const x=()=>{const t=document.createElement("canvas");return{canvas:t,ctx:t.getContext("2d")}},B=t=>{e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_S,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_T,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MAG_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MIN_FILTER,t?e.LINEAR_MIPMAP_LINEAR:e.LINEAR)},h=t=>{const a=e.createTexture();return e.bindTexture(e.TEXTURE_2D,a),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,1,1,0,e.RGBA,e.UNSIGNED_BYTE,new Uint8Array(4)),B(t),t&&e.generateMipmap(e.TEXTURE_2D),a},p=x(),y=(t,a,s,r)=>t.tex&&t.w===a&&t.h===s?(e.bindTexture(e.TEXTURE_2D,t.tex),!1):(t.tex&&e.deleteTexture(t.tex),t.tex=e.createTexture(),e.bindTexture(e.TEXTURE_2D,t.tex),B(r),e.texStorage2D(e.TEXTURE_2D,r?Math.floor(Math.log2(Math.max(a,s)))+1:1,e.RGBA8,a,s),t.w=a,t.h=s,!0),k=(t,a,s,r)=>{const f=a.width,u=a.height;if(y(t,f,u,s)&&(r=null),r&&p.ctx){const n=Math.min(f,Math.max(p.canvas.width,r.w)),v=Math.min(u,Math.max(p.canvas.height,r.h));(p.canvas.width!==n||p.canvas.height!==v)&&(p.canvas.width=n,p.canvas.height=v),r={x:Math.min(r.x,f-n),y:Math.min(r.y,u-v),w:n,h:v};const L=p.ctx;L.globalCompositeOperation="copy",L.imageSmoothingEnabled=!1,L.drawImage(a,r.x,r.y,r.w,r.h,0,0,r.w,r.h),e.texSubImage2D(e.TEXTURE_2D,0,r.x,u-r.y-r.h,e.RGBA,e.UNSIGNED_BYTE,p.canvas)}else r=null,e.texSubImage2D(e.TEXTURE_2D,0,0,0,e.RGBA,e.UNSIGNED_BYTE,a);return s&&e.generateMipmap(e.TEXTURE_2D),r??null},F=x(),X=x();if(!F.ctx||!X.ctx)return null;const E=12,O=new Map;let N=0;const b=(t,a)=>{const s=x();return s.canvas.width=t,s.canvas.height=a,s},P=(t,a,s,r)=>{const f=`${t}x${a}|${s}x${r}`;let u=O.get(f);if(!u){if(O.size>=E){let n="",v=1/0;for(const[D,G]of O)G.used<v&&([n,v]=[D,G.used]);const L=O.get(n);for(const D of L?[L.back,L.front]:[])D&&(D.canvas.width=D.canvas.height=0);O.delete(n)}u={back:b(t,a),front:null,used:0},O.set(f,u)}return s&&!u.front&&(u.front=b(s,r)),u.used=++N,u},Z={most:2},g=(t,a)=>{var f,u;const s=t.refraction;if(!s||(f=t.blob)!=null&&f.material||q(s.blurMix??1)<1)return 0;const r=Math.max(0,s.blur??0)*Math.min(1,Math.max(.05,((u=t.tune)==null?void 0:u.frostEdge)??1))*a;return r>0?q(Math.floor(Math.log2(r*.8)-.5),0,Z.most):0},W=new Map,V=x();if(!V.ctx)return null;const ee=[],Y=new Map,K=.5,ie=new Set,U=.25,$=2,Te=document.createElement("canvas"),ne=Te.getContext("2d",{willReadFrequently:!0}),xe=t=>{if(!ne)return null;const a=Math.max(1,Math.round(t.width*U)),s=Math.max(1,Math.round(t.height*U));return(Te.width<a||Te.height<s)&&(Te.width=Math.max(Te.width,a),Te.height=Math.max(Te.height,s)),ne.globalCompositeOperation="copy",ne.imageSmoothingQuality="high",ne.drawImage(t,0,0,t.width,t.height,0,0,a,s),ne.getImageData(0,0,a,s).data},Pe=(t,a)=>{if(t.length!==a.length)return!0;for(let s=0;s<t.length;s++)if(Math.abs(t[s]-a[s])>$)return!0;return!1};let Ie;const tt=()=>{if(Ie!==void 0)return Ie;Ie=null;const t=l(e.FRAGMENT_SHADER,vn),a=e.createProgram(),s=e.createFramebuffer();return!t||!a||!s||(e.attachShader(a,d),e.attachShader(a,t),e.bindAttribLocation(a,S,"a"),e.linkProgram(a),!e.getProgramParameter(a,e.LINK_STATUS))?null:(e.useProgram(a),e.uniform1i(e.getUniformLocation(a,"uWas"),4),e.uniform1i(e.getUniformLocation(a,"uNext"),5),e.useProgram(i),Ie={program:a,at:e.getUniformLocation(a,"uMix"),fbo:s,sure:!1},Ie)},ue=t=>{[t.pic,t.next]=[t.next,t.pic],t.since=0},Ue=(t,a,s,r)=>{const f=tt();if(!f)return ue(t);if(e.activeTexture(e.TEXTURE4),e.bindTexture(e.TEXTURE_2D,t.was.tex),e.activeTexture(e.TEXTURE5),e.bindTexture(e.TEXTURE_2D,t.next.tex),e.activeTexture(e.TEXTURE2),y(t.pic,t.w,t.h,!0),e.bindFramebuffer(e.FRAMEBUFFER,f.fbo),e.framebufferTexture2D(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,e.TEXTURE_2D,t.pic.tex,0),!f.sure&&(f.sure=!0,e.checkFramebufferStatus(e.FRAMEBUFFER)!==e.FRAMEBUFFER_COMPLETE))return e.bindFramebuffer(e.FRAMEBUFFER,null),Ie=null,ue(t);e.viewport(0,0,t.w,t.h),e.useProgram(f.program),e.uniform4f(f.at,t.dx,t.dy,a,0),e.drawArrays(e.TRIANGLES,0,3),e.bindFramebuffer(e.FRAMEBUFFER,null),e.useProgram(i),e.viewport(0,0,s,r),e.generateMipmap(e.TEXTURE_2D)},Le=400,Xe=2e3;let Be=!1,Ke=!1;const Ee={back:h(!0),front:h(!1)};e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_2D,Ee.front),e.activeTexture(e.TEXTURE0);const _e=120,st={reach:48,after:600};e.pixelStorei(e.UNPACK_FLIP_Y_WEBGL,!0),e.pixelStorei(e.UNPACK_PREMULTIPLY_ALPHA_WEBGL,!0),e.uniform1i(e.getUniformLocation(i,"uBack"),0),e.uniform1i(e.getUniformLocation(i,"uFront"),1),e.uniform1i(e.getUniformLocation(i,"uAround"),2);const rt={area:15e4,sigma:5,texel:2.5,most:3};e.uniform1i(e.getUniformLocation(i,"uFrostPic"),3);const bt=e.getUniformLocation(i,"uFrostPass");let ht=0;const oe={tex:null,fbo:null,w:0,h:0,broken:!1},so=(t,a)=>{if(oe.broken)return!1;if(oe.tex&&oe.w>=t&&oe.h>=a)return!0;const s=Math.max(oe.w,t),r=Math.max(oe.h,a);return oe.tex&&e.deleteTexture(oe.tex),oe.tex=e.createTexture(),e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_2D,oe.tex),B(!1),e.texStorage2D(e.TEXTURE_2D,1,e.RGBA8,s,r),oe.fbo??(oe.fbo=e.createFramebuffer()),e.bindFramebuffer(e.FRAMEBUFFER,oe.fbo),e.framebufferTexture2D(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,e.TEXTURE_2D,oe.tex,0),oe.broken=e.checkFramebufferStatus(e.FRAMEBUFFER)!==e.FRAMEBUFFER_COMPLETE,e.bindFramebuffer(e.FRAMEBUFFER,null),oe.w=s,oe.h=r,!oe.broken},We=new Map,ro=t=>(We.has(t)||We.set(t,e.getUniformLocation(i,t)),We.get(t)??null),Ae=[],it=[],dt=[],T=(t,a,s,r,f)=>{it.push(t),dt.push(s===void 0?1:r===void 0?2:f===void 0?3:4),Ae.push(a,s??0,r??0,f??0)},Ht=new Map,io=()=>{for(let t=0;t<it.length;t++){const a=t*4,s=Ae[a],r=Ae[a+1],f=Ae[a+2],u=Ae[a+3];let n=Ht.get(it[t]);if(n&&n[0]===s&&n[1]===r&&n[2]===f&&n[3]===u)continue;n?[n[0],n[1],n[2],n[3]]=[s,r,f,u]:(n=[s,r,f,u],Ht.set(it[t],n));const v=ro(it[t]);dt[t]===1?e.uniform1f(v,s):dt[t]===2?e.uniform2f(v,s,r):dt[t]===3?e.uniform3f(v,s,r,f):e.uniform4f(v,s,r,f,u)}},$t=new WeakMap,qe=new Set,Dt=window.matchMedia("(prefers-reduced-motion: reduce)");let ot=!1;const Ot=document.createElement("canvas");Ot.width=Ot.height=1;const vt=Ot.getContext("2d",{willReadFrequently:!0}),lo=/^(?:#[0-9a-f]{3,8}|(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\([^()]*\)|black|white|transparent)$/i,Bt=new Map,qt=t=>{if(!vt)return[1,1,1,1];const a=lo.test(t)&&!/currentcolor/i.test(t),s=a?Bt.get(t):void 0;if(s)return[s[0],s[1],s[2],s[3]];const r=document.createElement("span");r.style.color=t,document.body.appendChild(r);const f=getComputedStyle(r).color;r.remove(),vt.clearRect(0,0,1,1),vt.fillStyle=f,vt.fillRect(0,0,1,1);const[u,n,v,L]=vt.getImageData(0,0,1,1).data;return a&&(Bt.size>400&&Bt.clear(),Bt.set(t,[u/255,n/255,v/255,L/255])),[u/255,n/255,v/255,L/255]},le={x:0,y:0,active:!1,moved:!1,mix:0},he={x:0,y:0,over:null,id:-1},Ge=new Map;let yt=!1;const m=t=>t.canvas.parentElement,I=t=>!!t.blob&&Math.abs(he.x-(t.sx-t.bodyX+t.blob.x))<=t.blob.hx&&Math.abs(he.y-(t.sy+t.blob.y))<=t.blob.hy,C=(t,a)=>{if((Math.abs(he.x-a.sx)>a.hx||Math.abs(he.y-a.sy)>a.hy)&&!I(a))return!1;if(a.free)return!0;const s=m(t);return!!s&&he.over instanceof Node&&s.contains(he.over)&&!s.matches(':disabled, [data-disabled], [aria-disabled="true"]')},_=t=>{const a=m(t);for(const[s,r]of Ge){const f=m(s);if(s!==t&&!r.free&&s.visible&&a&&f&&f!==a&&a.contains(f)&&C(s,r))return!1}return!0},Q=(t,a,s)=>{const r=Ge.get(t);if(!r)return!1;const f=r.press||r.key,u=f?ut.press:0;if(s){const n=r.glow.x!==u;return r.glow.x=u,r.glow.v=0,n}return et(r.glow,u,f?{omega:2*Math.PI/Math.max(ut.rise,.01),zeta:q(1-ut.riseBounce,.05,1)}:{omega:2*Math.PI/Math.max(ut.fade,.01),zeta:1},a)},re=":is([role=option],[role=menuitem],[data-glass-item],[data-glass-pick])",ae=new Map,ke=(t,a=!1)=>{if(a)return{...ke(t),...dn};if(t<=0)return no;if(t>=1)return Oo;const s={...no};for(const r of Object.keys(s))s[r]=$e(no[r],Oo[r],t);return s},me=(t,a,s,r,f,u=!1,n=!1)=>{const v=m(t);if(!v)return null;let L=ae.get(t);L||(L={glow:{x:0,v:0},spread:{x:0,v:0},x:0,y:0,hold:0,level:0,small:0,height:0,by:-1,key:!1,choice:!1,halo:!1,brief:!1},ae.set(t,L));const D=v.getBoundingClientRect();L.glow.x<.08&&(L.spread.x=L.spread.v=0),L.x=a===void 0?0:q(a-(D.left+D.width/2),-D.width/2,D.width/2),L.y=s===void 0?0:q(s-(D.top+D.height/2),-D.height/2,D.height/2),L.choice=!!r,L.halo=u,L.brief=n,L.height=(r??f??v).offsetHeight,L.small=r?0:1-yo(2,2.4,(f??v).offsetWidth/Math.max(L.height,1));const G=ke(L.small,L.brief);return L.level=Math.min(Math.max(L.glow.x,0)+(r?G.select:1),G.stack),L.hold=G.hold,pe(),L},ft=(t,a,s)=>{const r=ae.get(t);if(!r)return!1;if(s){const D=r.glow.x!==0;return r.glow.x=r.glow.v=r.spread.x=r.spread.v=r.hold=0,D}const f=r.by!==-1||r.key||r.hold>0,u=r.hold>0;r.hold=Math.max(0,r.hold-a);const n=ke(r.small,r.brief),v=et(r.glow,f?r.level:0,{omega:f?n.riseSpeed:n.fadeSpeed,zeta:1},a),L=et(r.spread,f||r.glow.x>.004?1:0,{omega:n.spreadSpeed,zeta:1},a);return u||v||L&&r.glow.x>.004},Ct=t=>{const a=ae.get(t);if(!a||a.glow.x<=.004)return;const s=ke(a.small,a.brief),r=Math.max(.5,t.grow??1),f=q(a.spread.x),u=a.choice?s.selectReach+s.selectSpread*f:s.reach+s.spread*f;return{x:a.x/r,y:a.y/r,r:a.height*u,amount:Math.max(0,a.glow.x)*s.amount,blob:1,halo:a.halo?{around:"body",amount:s.halo}:void 0}},Ye=new Map,lt=t=>{let a=Ye.get(t);return a||(a={x:{x:0,v:0},y:{x:0,v:0},by:null,driftX:0,driftY:0,own:null,moved:"",scaled:""},Ye.set(t,a)),a},Lt=(t,a)=>{const s=t.getBoundingClientRect();return{x:s.left+s.width/2-a.x.x,y:s.top+s.height/2-a.y.x}},At=(t,a)=>{a.by=null,t.held=!1},Mt=(t,a,s)=>{const r=Ye.get(t);if(!r&&t.grow===void 0)return!1;const f=m(t);if(!f)return!1;const u=r??lt(t);u.by&&t.pull!==!0&&At(t,u);let n=1,v=1,L=!1;if(s)u.x.x=u.x.v=u.y.x=u.y.v=u.driftX=u.driftY=0;else if(u.by||u.x.x!==0||u.y.x!==0||u.x.v!==0||u.y.v!==0||u.driftX!==0||u.driftY!==0){const be=Math.max(f.offsetWidth,1),fe=Math.max(f.offsetHeight,1),De=Math.max(be,fe),we=De<=Me.smallUntil;let ve=0,Se=0;const J=u.by;if(J){const Re=Lt(f,u),zt=we?J.nowX-J.x-(Re.x-J.cx):J.nowX-q(J.nowX,Re.x-be/2,Re.x+be/2),Ut=we?J.nowY-J.y-(Re.y-J.cy):J.nowY-q(J.nowY,Re.y-fe/2,Re.y+fe/2),Kt=we?Me.smallReach+Me.smallReachPerPx*De:Math.min(Me.reachMax,Me.reach+Me.reachPerPx*De);ve=Ra(zt,Kt,Me.resistance),Se=Ra(Ut,Kt,Me.resistance),a>0&&(u.driftX+=((Re.x-J.lastX)/a-u.driftX)*Math.min(1,a*Me.driftIn),u.driftY+=((Re.y-J.lastY)/a-u.driftY)*Math.min(1,a*Me.driftIn)),J.lastX=Re.x,J.lastY=Re.y}else u.driftX=Math.abs(u.driftX)<1?0:u.driftX*Math.exp(-a*Me.driftOut),u.driftY=Math.abs(u.driftY)<1?0:u.driftY*Math.exp(-a*Me.driftOut);const Tt=J?{omega:2*Math.PI/(Me.follow+Me.followPerPx*J.size),zeta:1}:{omega:2*Math.PI/Me.release,zeta:1-Me.releaseBounce},Ve=et(u.x,ve,Tt,a),Et=et(u.y,Se,Tt,a),po=we?Me.smallStretchMax:Me.stretchMax,Oe=(Re,zt,Ut)=>Math.min(po,Me.stretch*Math.abs(Re.x)/zt+Me.stretchPerSpeed*Math.abs(Re.v)+Me.stretchPerDrift*Math.abs(Ut)),mt=Oe(u.x,be,u.driftX),Vt=Oe(u.y,fe,u.driftY);n=(1+mt)/Math.sqrt(1+Vt),v=(1+Vt)/Math.sqrt(1+mt),L=!!J||Ve||Et||u.driftX!==0||u.driftY!==0}const D=Math.abs(u.x.x)>.01||Math.abs(u.y.x)>.01,G=`${u.x.x.toFixed(3)}px`,A=`${u.y.x.toFixed(3)}px`,M=D?u.own?`calc(${u.own[0]} + ${G}) calc(${u.own[1]??"0px"} + ${A})`:`${G} ${A}`:"",R=t.grow??1,z=Math.abs(n-1)<1e-4&&Math.abs(v-1)<1e-4,H=z?R===1?"":R.toFixed(4):`${(R*n).toFixed(5)} ${(R*v).toFixed(5)}`;(M!==u.moved||H!==u.scaled)&&(L=!0),M!==u.moved&&(f.style.translate=u.moved=M),H!==u.scaled&&(f.style.scale=u.scaled=H),t.pulled||(t.pulled={x:0,y:0,sx:1,sy:1});const de=t.pulled;return de.x=D?u.x.x:0,de.y=D?u.y.x:0,de.sx=z?1:n,de.sy=z?1:v,L},ct=t=>{const a=le.x-t.screenX,s=le.y-t.screenY,r=Math.hypot(a,s),f=t.cursorLight?le.mix:0;return{aim:f>0&&r>.5?Math.round(Math.atan2(s,a)*(360/Math.PI))*Math.PI/360:-Math.PI/2,mix:f}},gt=(t,a)=>{const s=a.pointerLight!==!1?q(t.glow.x):0;if(s<=0)return null;const r=.2126*a.surface[0]+.7152*a.surface[1]+.0722*a.surface[2],f=t.onBlob&&t.blob?Math.max(t.blob.hx,t.blob.hy):Math.max(a.hx,a.hy),u=q(ut.size*2*f,ut.sizeMin,Math.max(ut.sizeMin,ut.sizeMax));return[t.x,t.y,u,s*q($e(ut.strengthDark,ut.strength,yo(.25,.6,r)))]},Fe=4,Je=Array.from({length:Fe},(t,a)=>["uNear","uNearShape","uNearTint","uNearLine","uNearLook","uNearShade","uNearMirror","uNearGlow","uNearLight"].map(s=>`${s}[${a}]`)),Ft=Array.from({length:Fe},(t,a)=>`uNearPair[${a}]`),Qe=Je[0].length*4+2,To=t=>{var a;return t.refraction?t.strength*Math.max(0,((a=t.tune)==null?void 0:a.mirror)??1)*q((1-t.refraction.frost)/.4):0},Ua=t=>{const a=t.reflection?q(t.reflection.height*te.reach,te.reachMin,Math.max(te.reachMin,te.reachMax)):0;return{deep:Math.max(.01,te.depth)*Math.max(1,Math.min(t.hx,t.hy,a||1/0)),reach:To(t)>0&&t.reflection?a:0,soft:Math.max(0,te.soft)*a}},St=new Map;let Eo=new Set,co=!1;const Xa=(t,a)=>{const s=m(t);if(!s||!a||a.width<2||a.height<2)return null;const r=a.scale&&a.scale>0?a.scale:1,f=Math.max(0,Math.min(a.radius,a.hx-.5,a.hy-.5)),u=a.refraction?(a.band??0)*a.unit:0;return{v:t,m:a,host:s,g:r,sx:a.screenX,sy:a.screenY,x:a.screenX+a.bodyX*r,y:a.screenY,hx:Math.max(a.hx,.5*a.unit)*r,hy:Math.max(a.hy,.5*a.unit)*r,r:f*r,fr:Math.min(Math.max(f,u),Math.max(0,Math.min(a.hx,a.hy)-.5))*r,rest:xn*a.unit*r,du:a.unit*r}},_o=t=>Number.parseInt(getComputedStyle(t).zIndex,10)||0,_a=(t,a,s,r,f)=>{const u=1/t.du,n=a.m,v=n.refraction,L=n.border?Math.max(0,n.borderWidth??1):0,D=n.border??n.color;f.push((a.x-t.sx)*u,(a.y-t.sy)*u,a.hx*u,a.hy*u),f.push(a.r*u,a.fr*u,Math.max(s*u,.001),Math.max(n.bevel,2)*a.du*u),f.push(n.color[0],n.color[1],n.color[2],v?q(v.frost):0),f.push(D[0],D[1],D[2],L>0?q(n.borderAlpha??1):0),f.push(((v==null?void 0:v.refract)??0)*a.du*u,v?1:0,L*a.g*u,ct(n).aim),f.push(n.shadow*n.strength,n.shadowSoftness*a.du*u,n.shadowOffset*a.du*u,a.du*u);const G=Ua(n),A=To(t.m);f.push(G.deep*a.g*u,G.reach*a.g*u,G.soft*a.g*u,A>0?To(n)/A:0);const M=n.glow??Ct(a.v);M?f.push((a.sx+M.x*a.g-t.sx)*u,(a.sy+M.y*a.g-t.sy)*u,M.r*a.g*u,Math.max(0,M.amount)):f.push(0,0,1,0);const R=Ge.get(a.v),z=R?gt(R,n):null;z?f.push((a.sx+z[0]*a.g-t.sx)*u,(a.sy+z[1]*a.g-t.sy)*u,z[2]*a.g*u,z[3]):f.push(0,0,1,0);const[H,de]=[_o(t.host),_o(a.host)];f.push((H!==de?de>H:t.host.compareDocumentPosition(a.host)&Node.DOCUMENT_POSITION_FOLLOWING)?1:0,r)},Wa=t=>{const a=[],s=new Set;for(const n of qe){if(n.button!==!0||!n.visible)continue;s.add(n);let v=t.get(n);v===void 0&&(v=n.lens(!1),t.set(n,v));const L=Xa(n,v);L&&a.push(L)}Eo=s;const r=new Set,f=new Set,u=new Set;for(const n of a){const v=[];for(const M of a){if(M===n||n.host.contains(M.host)||M.host.contains(n.host))continue;const R=fn(Math.min(n.rest,M.rest));if(R<=0)continue;const z=Math.max(Math.abs(M.x-n.x)-n.hx-M.hx,Math.abs(M.y-n.y)-n.hy-M.hy),H=R*(1-yo(.5,1,z/R));H>.05&&v.push({b:M,gap:z,k:H,join:(1-yo(R/4,R/2,z))*q(Rt.light)})}v.sort((M,R)=>M.gap-R.gap);const L=[],D=[];for(const{b:M,k:R,join:z}of v.slice(0,Fe))_a(n,M,R,z,L),D.push(M.host);const G=St.get(n.v);(((G==null?void 0:G.length)??0)!==L.length||L.some((M,R)=>M!==G[R]))&&r.add(n.v),L.length?(St.set(n.v,L),u.add(n.v)):St.delete(n.v);const A=n.v.near??[];(A.length!==D.length||D.some(M=>!A.includes(M)))&&(n.v.near=D.length?D:void 0,f.add(n.v))}for(const n of[...St.keys()])u.has(n)||(St.delete(n),r.add(n));return{changed:r,regrouped:f}},ko={grain:32,most:.85},Ga=(t,a,s,r,f,u)=>{var De,we;const n=a.refraction;if(!(n!=null&&n.part)||u||(n.blur??0)>0||(n.radial??0)>0||n.bezel&&n.bezel.depth>0||n.magnify<=-1||a.blob||a.droplet&&a.droplet.r>0||(De=a.droplets)!=null&&De.length||t.button===!0&&Rt.on&&((we=St.get(t))!=null&&we.length))return null;const v=a.unit,L=n.magnify>=0?1:1/(1+n.magnify),D=Math.max(a.hx,v/2)+2,G=Math.max(a.hy,v/2)+2,A=Math.abs(n.refract)*(1+.35*Math.abs(n.dispersion))*v,M=Math.max(n.blurCenter,n.blurEdge)+Math.log2(Math.max(v*s/2.27,.001)),R=2**(Math.ceil(Math.max(M,0))+2)+4,z=(ve,Se,J)=>{const Tt=Math.max(0,Math.floor(q(ve*s,0,J)-R)),Ve=Math.min(J,Math.ceil(q(Se*s,0,J)+R)),Et=Math.min(J,Math.ceil((Ve-Tt)/ko.grain)*ko.grain);return[Math.max(0,Math.min(Tt,J-Et)),Et]},[H,de]=z(a.cx+Math.min(0,L*(a.bodyX-D))-A,a.cx+Math.max(0,L*(a.bodyX+D))+A,r),[be,fe]=z(a.cy-L*G-A,a.cy+L*G+A,f);return de*fe<ko.most*r*f?{x:H,y:be,w:de,h:fe}:null},Ha=(t,a)=>!t||!!a&&t.x<=a.x&&t.y<=a.y&&t.x+t.w>=a.x+a.w&&t.y+t.h>=a.y+a.h,Yt={pad:3,most:.85},$a=(t,a,s,r,f,u)=>{var De;if(f||u||t.blob||t.droplet&&t.droplet.r>0||(De=t.droplets)!=null&&De.length)return null;const n=t.unit,v=Math.max(t.hx/n,.5),L=Math.max(t.hy/n,.5);let D=v,G=L,A=L;if(t.shadow*t.strength>0){const we=t.shadowSoftness,ve=t.shadowOffset;if(!(we>0)||!Number.isFinite(ve))return null;D=v+1.5*we,G=L+Math.max(0,we-ve,1.5*we-1.6*ve),A=L+Math.max(0,we+ve,1.5*we+1.6*ve)}const M=n*a,R=(t.cx+t.bodyX)/n,z=t.cy/n,H=Math.max(0,Math.floor((R-D)*M)-Yt.pad),de=Math.min(s,Math.ceil((R+D)*M)+Yt.pad),be=Math.max(0,Math.floor((z-G)*M)-Yt.pad),fe=Math.min(r,Math.ceil((z+A)*M)+Yt.pad);return de>H&&fe>be&&(de-H)*(fe-be)<Yt.most*s*r?{x:H,y:be,w:de-H,h:fe-be}:null},Ro=(t,a,s,r,f=!1,u=!1)=>{var sa,ra,ia,la,ca,ua,ha,da,fa,ga,ma,pa;const n=r!==void 0?r:t.lens(a);let v=$t.get(t);if(v||(v={sent:[],box:""},$t.set(t,v)),!n||n.width<2||n.height<2){t.ctx.clearRect(0,0,t.canvas.width,t.canvas.height),v.sent.length=0;return}const L=`${n.left}|${n.top}|${n.width}|${n.height}`;if(L!==v.box){v.box=L;const w=t.canvas.style;w.left=`${n.left}px`,w.top=`${n.top}px`,w.width=`${n.width}px`,w.height=`${n.height}px`}const D=Math.min(window.devicePixelRatio||1,2),G=Math.max(2,Math.round(n.width*D)),A=Math.max(2,Math.round(n.height*D));(t.canvas.width!==G||t.canvas.height!==A)&&(t.canvas.width=G,t.canvas.height=A,v.sent.length=0);const M=n.unit,R=n.refraction;let z=!0,H,de;const be=!!R&&R.paint.length>1,fe=g(n,D),De=R!=null&&R.part?Ga(t,n,D,G,A,fe):null;if(R){H=W.get(t),H||(H={back:{tex:null,w:0,h:0},front:{tex:null,w:0,h:0},w:0,h:0,skip:0,at:0,held:null,near:-1/0},W.set(t,H));const w=performance.now(),Ne=H.w===G&&H.h===A&&H.skip===fe,Ce=Ha(H.held,De);le.active&&Math.abs(le.x-n.screenX)<=n.width/2+st.reach&&Math.abs(le.y-n.screenY)<=n.height/2+st.reach&&(H.near=w);const He=u&&w-H.near>st.after;if(z=!s&&Ne&&Ce&&(f||He||w-H.at<_e),!z){const at=fe?Math.max(2,Math.ceil(G/2**fe)):G,nt=fe?Math.max(2,Math.ceil(A/2**fe)):A,ye=P(at,nt,be?G:0,be?A:0);ye.back.ctx.setTransform(1,0,0,1,0,0),ye.back.ctx.clearRect(0,0,at,nt),fe?ye.back.ctx.setTransform(at/n.width,0,0,nt/n.height,0,0):ye.back.ctx.setTransform(D,0,0,D,0,0),be&&ye.front&&(ye.front.ctx.setTransform(1,0,0,1,0,0),ye.front.ctx.clearRect(0,0,G,A),ye.front.ctx.setTransform(D,0,0,D,0,0)),z=R.paint(ye.back.ctx,(ye.front??X).ctx)===!1&&Ne&&Ce,z||(de=ye,H.w=G,H.h=A,H.skip=fe,H.at=w)}}Ae.length=it.length=dt.length=0;const we=R?q((1-R.frost)/.4):0,ve=n.strength*Math.max(0,((sa=n.tune)==null?void 0:sa.mirror)??1)*we,Se=ve>.001?n.reflection:void 0;if(a&&n.reflection&&!Se){const w=Y.get(t);w&&(w.due=!0)}let J,Tt=!1,Ve,Et=-1;if(Se){let w=Y.get(t);w||(tt(),w={pic:{tex:null,w:0,h:0},was:{tex:null,w:0,h:0},next:{tex:null,w:0,h:0},since:0,over:0,even:!1,dx:0,dy:0,glance:null,w:0,h:0,at:0,left:0,top:0,reach:0,due:!0,timer:0,busy:!1},Y.set(t,w)),Ve=w;const Ne=w,Ce=q(Se.height*te.reach,te.reachMin,Math.max(te.reachMin,te.reachMax)),He=Math.max(2,Math.ceil((n.width+2*Ce)*K)),at=Math.max(2,Math.ceil((n.height+2*Ce)*K)),nt=performance.now();if((a||Se.live&&s||w.w!==He||w.h!==at||w.reach!==Ce)&&(w.due=!0),!(w.due&&w.w&&t.around==="moving"&&!Se.live)){if(w.due&&w.w&&Be&&!Se.live&&nt-w.at<Xe)w.busy=!0;else if(w.due&&w.w&&nt-w.at<Le)w.timer||(w.timer=window.setTimeout(()=>{Ne.timer=0,Y.get(t)===Ne&&(t.repaint=!0,pe())},Le-(nt-w.at)));else if(w.due){w.due=!1,(V.canvas.width!==He||V.canvas.height!==at)&&(V.canvas.width=He,V.canvas.height=at);const ye=V.ctx;ye.setTransform(1,0,0,1,0,0),ye.clearRect(0,0,He,at),ye.setTransform(K,0,0,K,Ce*K,Ce*K),Se.paint(ye,Ce),J=w,w.since&&nt-w.since>=w.over&&ue(w);const wa=Math.max(0,Se.live?Math.min(te.fade,Le):te.fade),xa=w.pic.tex!==null&&w.w===He&&w.h===at&&w.reach===Ce,Fo=wa>0?xe(V.canvas):null;xa&&Fo&&w.glance&&Pe(Fo,w.glance)&&tt()?(Tt=!0,w.since=nt,w.over=wa,w.even=!!Se.live,w.dx=(n.left-w.left)*K/He,w.dy=-(n.top-w.top)*K/at):xa||(w.since=0),w.glance=Fo,w.w=He,w.h=at,w.at=nt,w.left=n.left,w.top=n.top,w.reach=Ce,ee.push(w),z=!1}}if(w.since){z=!1;const ye=(nt-w.since)/w.over;Et=ye>=1?1:w.even?ye:.5-.5*Math.cos(Math.PI*ye),ye<1&&ie.add(t)}T("uAroundBox",(w.left-n.left-w.reach)/M,(w.top-n.top-w.reach)/M,w.w/K/M,w.h/K/M),T("uAroundScale",K*M),T("uReach",Ce/M)}else T("uAroundBox",0,0,1,1),T("uAroundScale",1),T("uReach",0);T("uTextured",R?1:0),T("uRefract",(R==null?void 0:R.refract)??0),T("uMag",(R==null?void 0:R.magnify)??0),T("uDisp",(R==null?void 0:R.dispersion)??0),T("uBlurCenter",(R==null?void 0:R.blurCenter)??0),T("uBlurEdge",(R==null?void 0:R.blurEdge)??0),T("uBlurShift",Math.log2(Math.max(M*D/2.27,.001))),T("uFrost",(R==null?void 0:R.frost)??0),T("uBackSkip",fe),T("uFrostBlur",Math.max(0,(R==null?void 0:R.blur)??0)/M),T("uFrostMix",q((R==null?void 0:R.blurMix)??1));const po=Math.max(0,(R==null?void 0:R.radial)??0);T("uRadial",po*window.innerWidth/M,po*window.innerHeight/M);const Oe=R!=null&&R.bezel&&R.bezel.depth>0?R.bezel:void 0;T("uBezel",Oe?Oe.depth/M:0,Oe?Oe.bend/M:0,Oe?q(Oe.zoom??1,.25,8):1,Oe?Math.max(0,Oe.split??0):0),T("uBezelShine",Oe?q(Oe.shine??0):0),T("uCssPx",1/M),T("uSize",G,A),T("uUnit",M*D),T("uDevicePx",1/(M*D)),T("uCenter",n.cx/M,n.cy/M),T("uHalf",Math.max(n.hx/M,.5),Math.max(n.hy/M,.5));const mt=Math.max(0,Math.min(n.radius,n.hx-.5,n.hy-.5)/M);T("uRadius",mt);const Vt=R?Oe?Oe.depth/M:n.band??0:0;T("uBand",Vt);const Re=w=>Math.min(Math.max(w,Vt),Math.max(0,(Math.min(n.hx,n.hy)-.5)/M));T("uFieldRadius",Re(mt));const[zt,Ut,Kt,Qo]=n.corners?n.corners.map(w=>Math.max(0,Math.min(w,n.hx-.5,n.hy-.5)/M)):[mt,mt,mt,mt];T("uCorners",zt,Ut,Kt,Qo),T("uFieldCorners",Re(zt),Re(Ut),Re(Kt),Re(Qo)),T("uBodyX",n.bodyX/M),T("uDrop",(((ra=n.droplet)==null?void 0:ra.x)??0)/M,(((ia=n.droplet)==null?void 0:ia.r)??0)/M,(((la=n.droplet)==null?void 0:la.k)??0)/M);const Xt=n.droplets,Zo=Xt?Math.min(Ba.length,Xt.length):0;T("uDropCount",Zo);for(let w=0;w<Zo;w++)T(Ba[w],Xt[w].x/M,Xt[w].y/M,Xt[w].r/M,Xt[w].k/M);const j=n.blob;T("uBlob",((j==null?void 0:j.x)??0)/M,((j==null?void 0:j.y)??0)/M,((j==null?void 0:j.hx)??0)/M,((j==null?void 0:j.hy)??0)/M),T("uBlobShape",((j==null?void 0:j.r)??0)/M,((j==null?void 0:j.k)??0)/M),T("uBlobNeck",(((ca=j==null?void 0:j.neck)==null?void 0:ca.x)??0)/M,(((ua=j==null?void 0:j.neck)==null?void 0:ua.w)??0)/M),T("uBlobFade",((ha=j==null?void 0:j.fade)==null?void 0:ha.amount)??0,((da=j==null?void 0:j.fade)==null?void 0:da.reach)??.5);const se=j==null?void 0:j.material;T("uBlobMat",q((se==null?void 0:se.frost)??0),Math.max(0,(se==null?void 0:se.blur)??0)/M,Math.max(.05,(se==null?void 0:se.bendCurve)??1.6),.35*Math.max(.05,(se==null?void 0:se.bendDepth)??1)),T("uBlobLine",Math.max(0,(se==null?void 0:se.borderWidth)??0)/M,q((se==null?void 0:se.borderAlpha)??0),se?1:0,q((se==null?void 0:se.borderShade)??1));const Co=(se==null?void 0:se.color)??n.color;T("uBlobLook",Co[0],Co[1],Co[2],Math.max(0,(se==null?void 0:se.saturation)??((fa=n.tune)==null?void 0:fa.saturation)??1)),T("uBevel",Math.max(n.bevel,2));const Ze=n.tune??{};T("uRim",.55*n.strength*(Ze.rim??1)),T("uCaustic",.08*n.strength*(Ze.caustic??1)),T("uInner",.1*n.strength*(Ze.inner??1)),T("uTopRefl",.3*n.strength*(Ze.reflection??1)),T("uTopBase",.02*n.strength*(Ze.reflection??1)),T("uRimWidth",Math.max(.05,Ze.rimWidth??1)),T("uFresnel",.02*(Ze.fresnel??1));const ea=n.reflection?q(n.reflection.height*te.reach,te.reachMin,Math.max(te.reachMin,te.reachMax)):0,Ya=Math.max(.01,te.depth)*Math.max(1,Math.min(n.hx,n.hy,ea||1/0))/M;T("uMirror",q(te.line)*ve,te.band*ve,Ya,q(te.dim)),T("uSoft",Math.max(0,te.soft)*ea/M);const Lo=Math.max(te.near+te.mid+te.far,.001);T("uSeen",te.near/Lo,te.mid/Lo,te.far/Lo,Math.max(0,te.gain)),T("uBounce",Math.max(0,te.bounce),q(te.tint)*we),T("uFall",Math.max(.05,te.fall)),T("uUnder",Math.max(0,te.under),Math.max(te.under+.001,te.underFull)),T("uBendCurve",Math.max(.05,Ze.bendCurve??1.6)),T("uEdgeBand",.35*Math.max(.05,Ze.bendDepth??1)),T("uSaturation",Math.max(0,Ze.saturation??1)),T("uFrostEdge",Math.max(.05,Ze.frostEdge??1)),T("uShadow",n.shadow*n.strength),T("uShadowSoft",n.shadowSoftness),T("uShadowOffset",n.shadowOffset),T("uShadowFlush",n.shadowFlush?1:0),T("uSurface",...n.surface),T("uColor",...n.color),T("uEdgeClear",n.edgeClear),T("uBorder",...n.border??n.color);const Ao=n.outline&&n.outline.alpha>0?Math.max(0,n.outline.width):0;T("uBorderWidth",n.border?(Math.max(0,n.borderWidth??1)+Ao)/M:0),T("uOutline",...((ga=n.outline)==null?void 0:ga.color)??n.color,Ao?q(n.outline.alpha):0),T("uOutlineWidth",Ao/M),T("uBorderAlpha",q(n.borderAlpha??1));const{aim:ta,mix:ja}=ct(n);T("uLightDir",Math.cos(ta),Math.sin(ta)),T("uLightMix",ja);const ce=n.glow??Ct(t);T("uGlow",((ce==null?void 0:ce.x)??0)/M,((ce==null?void 0:ce.y)??0)/M,((ce==null?void 0:ce.r)??0)/M,Math.max(0,(ce==null?void 0:ce.amount)??0)),T("uGlowHalo",ce!=null&&ce.halo?ce.halo.around==="blob"&&j?2:1:0,q(((ma=ce==null?void 0:ce.halo)==null?void 0:ma.amount)??0)),T("uGlowBlob",q((ce==null?void 0:ce.blob)??1));let ge=Ge.get(t);const Nt=n.lightOf&&n.lightOf!==t?Ge.get(n.lightOf):void 0;if(Nt)ge={...Nt,x:Nt.x+Nt.sx-Nt.bodyX-n.screenX,y:Nt.y+Nt.sy-n.screenY};else if(n.pointerLight!==!1){if(!ge){const Ne=m(t);ge={glow:{x:0,v:0},x:0,y:0,press:!1,key:!1,free:!!Ne&&getComputedStyle(Ne).pointerEvents==="none",sx:0,sy:0,hx:0,hy:0,bodyX:0,blob:null,onBlob:!1},Ge.set(t,ge)}ge.sx=n.screenX+n.bodyX,ge.sy=n.screenY,ge.hx=n.hx,ge.hy=n.hy,ge.bodyX=n.bodyX,ge.blob=j?{x:j.x,y:j.y,hx:j.hx,hy:j.hy}:null;const w=ge.press||he.id!==-1&&C(t,ge)&&_(t);w!==ge.press&&(yt=!0,w&&(ge.x=he.x-n.screenX,ge.y=he.y-n.screenY,ge.onBlob=I(ge)&&(Math.abs(he.x-ge.sx)>ge.hx||Math.abs(he.y-ge.sy)>ge.hy))),ge.press=w}const Jt=ge?gt(ge,n):null;Jt?T("uLight",Jt[0]/M,Jt[1]/M,Jt[2]/M,Jt[3]):T("uLight",0,0,1,0);const kt=t.button===!0&&Rt.on?St.get(t):void 0,wo=kt?Math.min(Fe,kt.length/Qe):0;T("uNearCount",wo),wo&&T("uNearFade",Math.max(.01,Rt.lightFade));for(let w=0;w<wo;w++){const Ne=Je[w];for(let Ce=0;Ce<Ne.length;Ce++){const He=w*Qe+Ce*4;T(Ne[Ce],kt[He],kt[He+1],kt[He+2],kt[He+3])}T(Ft[w],kt[w*Qe+Qe-2],kt[w*Qe+Qe-1])}if(z&&v.sent.length===Ae.length&&Ae.every((w,Ne)=>w===v.sent[Ne]))return;v.sent=Ae.slice(),(o.width<G||o.height<A)&&(o.width=Math.max(o.width,G),o.height=Math.max(o.height,A)),e.viewport(0,0,G,A),e.activeTexture(e.TEXTURE0),H&&de?H.held=k(H.back,de.back.canvas,!0,De):e.bindTexture(e.TEXTURE_2D,(H==null?void 0:H.back.tex)??Ee.back),e.activeTexture(e.TEXTURE1),H&&(de!=null&&de.front)&&be?k(H.front,de.front.canvas,!1):e.bindTexture(e.TEXTURE_2D,be&&(H==null?void 0:H.front.tex)||Ee.front),J&&Tt?([J.pic,J.was]=[J.was,J.pic],e.activeTexture(e.TEXTURE5),k(J.next,V.canvas,!0)):J&&(e.activeTexture(J.since?e.TEXTURE5:e.TEXTURE2),k(J.since?J.next:J.pic,V.canvas,!0)),Ve!=null&&Ve.since&&(Et>=1?ue(Ve):Ue(Ve,Et,G,A)),e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_2D,(Ve==null?void 0:Ve.pic.tex)||Ee.back),io();const oa=R&&!(j!=null&&j.material)?Math.max(0,R.blur??0)*Math.min(1,Math.max(.05,Ze.frostEdge??1))*D:0,pt=oa>=rt.sigma&&4*n.hx*n.hy*D*D>=rt.area?Math.min(rt.most,Math.floor(oa/rt.texel)):0,aa=pt>=2?Math.ceil(G/pt)+1:0,na=pt>=2?Math.ceil(A/pt)+1:0;if(pt>=2&&so(aa,na)){const w=1/(pt*oe.w),Ne=1/(pt*oe.h);e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_2D,Ee.front),e.bindFramebuffer(e.FRAMEBUFFER,oe.fbo),e.invalidateFramebuffer(e.FRAMEBUFFER,[e.COLOR_ATTACHMENT0]),e.viewport(0,0,aa,na),e.uniform4f(bt,1,pt,w,Ne),e.drawArrays(e.TRIANGLES,0,3),e.bindFramebuffer(e.FRAMEBUFFER,null),e.viewport(0,0,G,A),e.bindTexture(e.TEXTURE_2D,oe.tex),e.uniform4f(bt,2,pt,w,Ne),ht=2}else ht&&(e.uniform4f(bt,0,1,0,0),ht=0);const ze=$a(n,D,G,A,wo,!!(ce!=null&&ce.halo));ze&&(e.enable(e.SCISSOR_TEST),e.scissor(ze.x,A-ze.y-ze.h,ze.w,ze.h)),e.drawArrays(e.TRIANGLES,0,3),t.ctx.clearRect(0,0,G,A),ze?(e.disable(e.SCISSOR_TEST),t.ctx.drawImage(o,ze.x,o.height-A+ze.y,ze.w,ze.h,ze.x,ze.y,ze.w,ze.h)):t.ctx.drawImage(o,0,o.height-A,G,A,0,0,G,A),(pa=t.drawn)==null||pa.call(t)},jt=new Set,Wo=t=>{let a=!1;for(const s of[...jt])s(t)?a=!0:jt.delete(s);return a};let uo=!1,ho=0;const Go=t=>{const a=ho?Math.min((t-ho)/1e3,.03333333333333333):.016666666666666666;ho=t,uo=Wo(a),uo?requestAnimationFrame(Go):ho=0},Ho=()=>{uo||!jt.size||(uo=!0,requestAnimationFrame(Go))};let fo=0,go=0;const qa=t=>{if(fo=0,ot)return;const a=go?Math.min((t-go)/1e3,1/30):1/60;go=t;const s=Dt.matches,r=le.active&&!s?1:0,f=le.mix;le.mix+=(r-le.mix)*Math.min(1,a*6),Math.abs(le.mix-r)<.002&&(le.mix=r);const u=le.moved||le.mix!==f;le.moved=!1;let n=le.mix!==r;Be=Ke||n,Wo(a)&&(n=Be=!0);const v=[];let L=!1,D=!1,G=co;co=!1;for(const A of qe){const M=A.step(a,s),R=Mt(A,a,s),z=M||R,H=Q(A,a,s),de=ft(A,a,s),be=H||de;(z||be)&&(n=Be=!0);const fe=A.button===!0;fe&&A.visible!==Eo.has(A)&&(G=!0);let De=ie.delete(A);if(!A.visible)continue;const we=A.repaint===!0;if(A.around==="changed"){const ve=Y.get(A);ve&&L?D=!0:(A.around=void 0,ve&&(L=De=ve.due=!0))}if(z||be||A.dirty||we||u||De){const ve=!(z||be||A.dirty||we||u),Se=A.dirty;A.dirty=!1,A.repaint=!1;const J=!(z||be||Se||we);fe?v.push({v:A,refresh:Se,repaint:z||Se||we,kept:ve,lightOnly:J}):Ro(A,Se,z||Se||we,void 0,ve,J)}}if(v.length||G){const A=new Map;for(const z of v)A.set(z.v,z.v.lens(z.refresh));const{changed:M,regrouped:R}=Wa(A);for(const z of v)Ro(z.v,z.refresh,z.repaint||R.has(z.v),A.get(z.v),z.kept,z.lightOnly&&!M.has(z.v)&&!R.has(z.v));for(const z of M)z.visible&&!v.some(H=>H.v===z)&&Ro(z,!1,R.has(z),A.get(z))}if(yt&&(n=!0),yt=!1,n)for(const A of ee)A.busy=!0;if(ee.length=0,Ke=n,n)pe();else{fo||(go=0);let A=!1;for(const[M,R]of Y)R.busy&&(R.busy=!1,R.due=!0,R.at=0,M.repaint=!0,A=!0);A&&pe()}(ie.size||D)&&pe()},pe=()=>{!fo&&!ot&&(fo=requestAnimationFrame(qa))},mo=()=>{for(const t of qe)t.dirty=!0;pe()},$o=120,je={at:0,timer:0,boxes:new Set,beside:new Set},qo=()=>{const t=$o-(performance.now()-je.at);if(t>1){je.timer=window.setTimeout(qo,t);return}je.timer=0,je.boxes.clear();let a=!1;for(const s of je.beside)qe.has(s)&&(s.around="changed",a=!0);je.beside.clear(),a&&pe()};window.addEventListener("scroll",t=>{const a=t.target instanceof Element?t.target:null;if(!(!a||!Y.size)){if(!je.boxes.has(a)){je.boxes.add(a);let s;for(const[r,f]of Y){if(!r.visible||!f.w||je.beside.has(r)||a.contains(r.canvas))continue;s??(s=a.getBoundingClientRect());const u=r.canvas.getBoundingClientRect();s.right>u.left-f.reach&&s.left<u.right+f.reach&&s.bottom>u.top-f.reach&&s.top<u.bottom+f.reach&&(je.beside.add(r),r.around="moving")}}je.at=t.timeStamp,je.timer||(je.timer=window.setTimeout(qo,$o))}},{passive:!0,capture:!0}),window.addEventListener("pointermove",t=>{t.pointerType==="mouse"&&(le.x=t.clientX,le.y=t.clientY,le.active=!0,le.moved=!0,pe())},{passive:!0}),document.documentElement.addEventListener("pointerleave",()=>{le.active=!1,le.moved=!0,pe()}),window.addEventListener("pointerdown",t=>{var u;if(t.button!==0||Dt.matches||!(t.target instanceof Node)||Do.has(t))return;let a=null,s=null;for(const n of qe){const v=m(n);if(!(n.pull!==!0||!v||!v.contains(t.target)||v.matches(':disabled, [data-disabled], [aria-disabled="true"]'))){if((u=Ye.get(n))!=null&&u.by)return;(!s||s.contains(v))&&(a=n,s=v)}}if(!a||!s)return;const r=lt(a);if(!r.moved){const n=getComputedStyle(s).translate;r.own=!n||n==="none"?null:n.split(" ")}const f=Lt(s,r);r.by={id:t.pointerId,x:t.clientX,y:t.clientY,nowX:t.clientX,nowY:t.clientY,cx:f.x,cy:f.y,lastX:f.x,lastY:f.y,size:Math.max(s.offsetWidth,s.offsetHeight)},r.driftX=r.driftY=0,a.held=!0,pe()},{passive:!0,capture:!0}),window.addEventListener("pointermove",t=>{var a;for(const s of Ye.values())((a=s.by)==null?void 0:a.id)===t.pointerId&&(s.by.nowX=t.clientX,s.by.nowY=t.clientY,pe())},{passive:!0,capture:!0});const Yo=t=>{var a;for(const[s,r]of Ye)((a=r.by)==null?void 0:a.id)===t.pointerId&&(At(s,r),pe())};window.addEventListener("pointerup",Yo,{passive:!0,capture:!0}),window.addEventListener("pointercancel",Yo,{passive:!0,capture:!0});const Bo=()=>{le.moved=!0,pe()};window.addEventListener("pointermove",t=>{t.pointerId===he.id&&(he.x=t.clientX,he.y=t.clientY,he.over=t.target,Bo())},{passive:!0,capture:!0}),window.addEventListener("pointerdown",t=>{t.button!==0||Do.has(t)||(he.x=t.clientX,he.y=t.clientY,he.over=t.target,he.id=t.pointerId,Bo())},{passive:!0,capture:!0});const jo=t=>{if(t.pointerId===he.id){he.id=-1;for(const a of Ge.values())a.press=!1;Bo()}};window.addEventListener("pointerup",jo,{passive:!0,capture:!0}),window.addEventListener("pointercancel",jo,{passive:!0,capture:!0}),window.addEventListener("pointerdown",t=>{if(t.button!==0||Do.has(t)||!(t.target instanceof Node))return;const a=t.target instanceof Element?t.target.closest(re):null,s=a&&!a.matches('[data-disabled], [aria-disabled="true"]')?a:null;let r=null,f=null;for(const n of qe){const v=m(n);!v||v.matches(':disabled, [data-disabled], [aria-disabled="true"]')||(n.button===!0?!(n.pressArea??v).contains(t.target):!s||n.choices===!1||!n.visible||!v.contains(s))||(!f||f.contains(v))&&(r=n,f=v)}const u=r&&me(r,t.clientX,t.clientY,r.button===!0?void 0:s??void 0);u&&(u.by=t.pointerId)},{passive:!0,capture:!0});const Vo=t=>{for(const a of ae.values())a.by===t.pointerId&&(a.by=-1,pe())};window.addEventListener("pointerup",Vo,{passive:!0,capture:!0}),window.addEventListener("pointercancel",Vo,{passive:!0,capture:!0});const Ko=t=>{if(t.key!==" "&&t.key!=="Enter")return;const a=t.type==="keydown";if(a&&t.repeat)return;if(!a){for(const v of ae.values())v.key=!1;return pe()}const s=document.activeElement;if(!s)return;const r=s.closest(re),f=r&&!r.matches('[data-disabled], [aria-disabled="true"]')?r:null;let u=null,n=null;for(const v of qe){const L=m(v);if(!(!L||L.matches(':disabled, [data-disabled], [aria-disabled="true"]')))if(v.button===!0){if(!s.contains(v.canvas))continue;const D=me(v);D&&(D.key=!0)}else f&&v.choices!==!1&&v.visible&&L.contains(f)&&(!n||n.contains(L))&&(u=v,n=L)}if(u&&f){const v=f.getBoundingClientRect(),L=me(u,v.left+v.width/2,v.top+v.height/2,f);L&&(L.key=!0)}pe()};window.addEventListener("keydown",Ko,!0),window.addEventListener("keyup",Ko,!0),window.addEventListener("focusout",()=>{for(const t of ae.values())t.key=!1;pe()},!0);const Jo=t=>{if(t.key!==" "&&t.key!=="Enter")return;const a=t.type==="keydown";if(a&&t.repeat)return;const s=document.activeElement;for(const[r,f]of Ge){const u=a&&!f.free&&!!s&&s.contains(r.canvas);u&&!f.key&&!f.press&&(f.x=f.bodyX,f.y=0),f.key=u}pe()};return window.addEventListener("keydown",Jo,!0),window.addEventListener("keyup",Jo,!0),window.addEventListener("focusout",()=>{for(const t of Ge.values())t.key=!1;pe()},!0),new MutationObserver(mo).observe(document.documentElement,{attributes:!0,attributeFilter:["class","data-theme","style"]}),new MutationObserver(mo).observe(document.body,{attributes:!0,attributeFilter:["data-theme"],subtree:!0}),window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change",mo),window.addEventListener("resize",mo,{passive:!0}),o.addEventListener("webglcontextlost",()=>{ot=!0;for(const t of qe)t.lost(),t.ctx.clearRect(0,0,t.canvas.width,t.canvas.height);for(const[t,a]of Ye){const s=m(t);t.held=!1,s&&a.moved&&(s.style.translate=""),s&&a.scaled&&(s.style.scale="")}Ye.clear(),Ho(),So=void 0}),{add:t=>{qe.add(t),co=!0,pe()},remove:t=>{qe.delete(t),Ge.delete(t),ae.delete(t),t.button===!0&&(co=!0,pe()),St.delete(t),Eo.delete(t),t.near=void 0;const a=Ye.get(t);if(a){Ye.delete(t),t.held=!1;const f=m(t);f&&a.moved&&(f.style.translate=""),f&&a.scaled&&(f.style.scale="")}const s=Y.get(t);s&&(Y.delete(t),ie.delete(t),clearTimeout(s.timer),e.deleteTexture(s.pic.tex),e.deleteTexture(s.was.tex),e.deleteTexture(s.next.tex));const r=W.get(t);r&&(W.delete(t),e.deleteTexture(r.back.tex),e.deleteTexture(r.front.tex))},wake:pe,light:(t,a)=>{t.button===!0||a!=null&&a.press?me(t,void 0,void 0,void 0,a==null?void 0:a.on,(a==null?void 0:a.press)===!0&&t.button!==!0,a==null?void 0:a.brief):me(t,void 0,void 0,(a==null?void 0:a.on)??m(t)??void 0,void 0,!1,a==null?void 0:a.brief)},lit:t=>{var a,s;return(((a=ae.get(t))==null?void 0:a.glow.x)??0)>.004||(((s=Ge.get(t))==null?void 0:s.glow.x)??0)>.004},drive:t=>(jt.add(t),ot?Ho():pe(),()=>void jt.delete(t)),resolveColor:qt}}let So;function Sn(){return typeof window>"u"?null:(So===void 0&&(So=Mn()),So)}const Tn=`
${gn}
/* Layered, so a utility class on the host (absolute, fixed) still wins over relative. */
@layer components{:where([data-glass-host]){position:relative;isolation:isolate}}
/* Unlayered on purpose: once the glass draws, it must beat the host's own fill utilities. */
/* No grey flash on a tap: the glass answers the press itself. */
[data-glass-host],[data-glass-anchor]{-webkit-tap-highlight-color:transparent}
[data-glass-host][data-glass-ready]{background:transparent!important;border-color:transparent!important;box-shadow:none!important;-webkit-backdrop-filter:none!important;backdrop-filter:none!important}
@keyframes glass-marquee{to{transform:translateX(-50%)}}
[data-glass-marquee]{animation:glass-marquee var(--glass-marquee-duration,5s) linear infinite}
/* Swapped labels and icons rise from a soft blur; a check draws itself in. */
@keyframes glass-in{from{opacity:0;filter:blur(3px);transform:translateY(4px)}}
[data-glass-in]{animation:glass-in var(--glass-swap-time,.38s) var(--glass-swap-ease,cubic-bezier(.2,.8,.2,1)) both}
/* What a button says changes letter by letter, each letter out of a blur and the dark (GlassSwap). */
@keyframes glass-letter{from{opacity:0;filter:blur(10px) brightness(0)}}
[data-glass-letter]{animation:glass-letter var(--glass-letter-time,.4s) var(--glass-letter-ease,ease-out) both;animation-delay:calc(var(--glass-c,0) * .01s)}
@keyframes glass-draw{from{stroke-dashoffset:25}}
[data-glass-draw]{stroke-dasharray:25;animation:glass-draw .42s cubic-bezier(.65,0,.35,1) .12s both}
@keyframes glass-spin{to{transform:rotate(1turn)}}
[data-glass-spin]{animation:glass-spin .8s linear infinite}
[data-glass-ready] [data-glass-fallback]{visibility:hidden}
/* A hidden fallback stops moving too. Its marquee ran on unseen, on the main thread, and made the browser work out the page's layers again on every frame of anything else on the page. */
[data-glass-ready] [data-glass-fallback] [data-glass-marquee]{animation:none}
/* Reduced motion keeps what is not movement: a swap fades, a spinner breathes instead of turning. */
@keyframes glass-fade{from{opacity:0}}
@keyframes glass-breathe{50%{opacity:.35}}
@media (prefers-reduced-motion:reduce){[data-glass-marquee],[data-glass-draw]{animation:none}[data-glass-in],[data-glass-letter]{animation:glass-fade .15s ease-out both}[data-glass-spin]{animation:glass-breathe 1.6s ease-in-out infinite}}
`;let Ca=!1;function En(){if(Ca||typeof document>"u")return;let o=document.getElementById("liquid-glass-styles");o||(o=document.createElement("style"),o.id="liquid-glass-styles",o.textContent=Tn,document.head.appendChild(o)),Ca=!0}const zo=80,Mo=zo*1.28/120,kn=.1,Rn=.24,Bn=100,Cn=80,Ln={omega:11.5,zeta:.84},An={omega:10.5,zeta:.92},La=.58,Fn={position:"absolute",zIndex:30,maxWidth:"none",pointerEvents:"none",width:0,height:0};function oo(o,e,l){const d=getComputedStyle(o).borderTopLeftRadius,c=d.endsWith("%")?Math.min(e,l)*Number.parseFloat(d)/100:Number.parseFloat(d)||0;return Math.min(c,Math.min(e,l)/2)}const Aa=new WeakMap;function Fa(o,e,l,d,c,i,S,x){let B=Aa.get(e);B||(B=new Map,Aa.set(e,B));let h=B.get(l);if(!h){const p=e.cloneNode(!0);p.removeAttribute("class"),p.setAttribute("xmlns","http://www.w3.org/2000/svg"),p.setAttribute("width",String(i)),p.setAttribute("height",String(S)),p.style.color=l,h=new Image,h.onload=x,h.src=`data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(p))}`,B.set(l,h)}h.complete&&h.naturalWidth&&o.drawImage(h,d,c,i,S)}const Pt=o=>!!o&&o!=="transparent"&&!/rgba\(.*,\s*0\)$/.test(o)&&!/\/\s*0\)$/.test(o),Na=new WeakMap;function Nn(o){if(!o.complete||o.naturalWidth<=0)return!1;const e=Na.get(o);if(e!==void 0)return e;let l=!1;try{const d=document.createElement("canvas");d.width=1,d.height=1;const c=d.getContext("2d",{willReadFrequently:!0});c&&(c.drawImage(o,0,0,1,1),c.getImageData(0,0,1,1),l=!0)}catch{}return Na.set(o,l),l}function Pa(o){const e=/blur\(([\d.]+)px\)/.exec(o);return e&&Number.parseFloat(e[1])||0}function Pn(o,e,l,d,c,i,S,x,B){const h=l.getBoundingClientRect();let p;try{p=Intl.getCanonicalLocales(document.documentElement.lang)[0]}catch{}const y=l.classList.contains("tab-segment-row")||l.classList.contains("mobile-floating-tabbar"),k=l.closest(".glass-card, .floating-sidebar, .glass-sidebar")??(y?l:null),F=document.querySelector("[data-app-wallpaper]");if(F&&h.width>1&&h.height>1){const E=getComputedStyle(F),O=Pa(E.filter),N=k?getComputedStyle(k,"::before"):null,b=N?Pa(N.backdropFilter||N.getPropertyValue("-webkit-backdrop-filter")||""):0,P=Math.min(18,O+b),Z={left:h.left-d,top:h.top-c,right:h.right+d,bottom:h.bottom+i};o.save(),P>.3&&(o.filter=`blur(${P.toFixed(1)}px) saturate(1.45)`),hn(o,F,{origin:{left:h.left,top:h.top},region:Z,onStale:B}),o.restore(),N&&Pt(N.backgroundColor)&&(o.save(),y&&k===l&&(o.beginPath(),o.roundRect(0,0,h.width,h.height,oo(l,h.width,h.height)),o.clip()),o.fillStyle=N.backgroundColor,o.fillRect(-d,-c,h.width+d*2,h.height+c+i),o.restore())}else if(y&&h.width>1&&h.height>1){const E=getComputedStyle(l),O=getComputedStyle(l,"::before").backgroundColor,N=Pt(E.backgroundColor)?E.backgroundColor:Pt(O)?O:"";N&&(o.beginPath(),o.roundRect(0,0,h.width,h.height,oo(l,h.width,h.height)),o.fillStyle=N,o.fill())}const X=E=>{var Z;if(E instanceof HTMLCanvasElement||E.classList.contains("liquid-segment-thumb")||E.hasAttribute("data-glass-skip"))return;const O=getComputedStyle(E);if(O.display==="none"||O.visibility==="hidden")return;const N=E.getBoundingClientRect(),b=N.left-h.left,P=N.top-h.top;if(E instanceof SVGSVGElement){if(N.width<1||N.height<1)return;Fa(o,E,x(O.color),b,P,N.width,N.height,B),Fa(e,E,S,b,P,N.width,N.height,B);return}if(E instanceof HTMLImageElement){if(N.width>=1&&N.height>=1&&Nn(E)){const g=oo(E,N.width,N.height);for(const W of[o,e])W.save(),g>0&&(W.beginPath(),W.roundRect(b,P,N.width,N.height,g),W.clip()),W.drawImage(E,b,P,N.width,N.height),W.restore()}return}if(E!==l&&O.display!=="contents"&&N.width>1&&N.height>1){const g=oo(E,N.width,N.height);Pt(O.backgroundColor)&&(o.beginPath(),o.roundRect(b,P,N.width,N.height,g),o.fillStyle=O.backgroundColor,o.fill());const W=Number.parseFloat(O.borderTopWidth)||0;W>0&&O.borderTopStyle!=="none"&&Pt(O.borderTopColor)&&(o.beginPath(),o.roundRect(b+W/2,P+W/2,N.width-W,N.height-W,Math.max(0,g-W/2)),o.lineWidth=W,o.strokeStyle=O.borderTopColor,o.stroke())}for(const g of E.childNodes)if(g instanceof Element)X(g);else if(g.nodeType===Node.TEXT_NODE&&((Z=g.textContent)!=null&&Z.trim())){const W=document.createRange();W.selectNodeContents(g);const V=W.getBoundingClientRect();if(V.width<1)continue;const ee=g.textContent.trim(),Y=O.textTransform==="uppercase"?ee.toLocaleUpperCase(p):O.textTransform==="lowercase"?ee.toLocaleLowerCase(p):ee;for(const[K,ie]of[[o,x(O.color)],[e,S]]){K.font=`${O.fontStyle} ${O.fontWeight} ${O.fontSize} ${O.fontFamily}`,K.letterSpacing=O.letterSpacing==="normal"?"0px":O.letterSpacing,K.textAlign="left",K.textBaseline="alphabetic";const U=K.measureText(Y);K.fillStyle=ie,K.fillText(Y,V.left-h.left,V.top-h.top+(V.height-U.fontBoundingBoxAscent-U.fontBoundingBoxDescent)/2+U.fontBoundingBoxAscent)}}};X(l)}function to(o){return o.closest("[hidden]")!=null||o.offsetParent===null||o.getClientRects().length===0}function Dn({containerRef:o,activeSelector:e}){const l=Qt.useRef(null),d=Qt.useRef(null),c=Qt.useRef(null);return Qt.useEffect(()=>{En();const i=o.current,S=l.current,x=d.current;if(!i||!S||!x)return;x.style.opacity="0";const B=x.getContext("2d"),h=B?Sn():null,p=window.matchMedia("(prefers-reduced-motion: reduce)"),y=m=>{S.style.width=`${m.w}px`,S.style.height=`${m.h}px`,S.style.borderRadius=m.r===null?"9999px":`${m.rPx}px`,S.style.transform=`translate3d(${m.x-m.w/2}px, ${m.y-m.h/2}px, 0)`},k=m=>{if(!m||m.w<=0||m.h<=0){S.style.opacity="0";return}y(m),S.style.opacity="1"},F=()=>{const m=i.getBoundingClientRect();return[...i.children].filter(I=>I instanceof HTMLElement&&!I.classList.contains("liquid-segment-thumb")&&!I.hasAttribute("data-glass-skip")).map(I=>{const C=I.getBoundingClientRect();return{el:I,x:C.left-m.left+C.width/2,y:C.top-m.top+C.height/2,w:C.width,h:C.height}}).filter(I=>I.w>1&&I.h>1)},X=()=>{if(to(i))return null;const m=i.querySelector(e);if(!m||!i.contains(m))return null;const I=i.getBoundingClientRect(),C=m.getBoundingClientRect();if(C.width<2||C.height<2)return null;const _=oo(m,C.width,C.height),Q=_>=Math.min(C.width,C.height)/2-.5;return{el:m,box:{x:C.left-I.left+C.width/2,y:C.top-I.top+C.height/2,w:C.width,h:C.height,r:Q?null:_,rPx:_}}};if(!h||!B){const m=()=>{const C=X();k((C==null?void 0:C.box)??null)};c.current=m,m();const I=new ResizeObserver(m);return I.observe(i),()=>{I.disconnect(),c.current=null}}let E=null,O=null,N=!0,b=!1,P=!1,Z=!1,g=-1,W=!1,V=null,ee=null,Y=!1,K=!1,ie=0,U=0,$=null,Te=[.95,.96,.98],ne=[.94,.95,.97],xe="#000000",Pe=[.94,.95,.97];const Ie=m=>{const[I,C,_]=m.map(Q=>Q<=.04045?Q/12.92:((Q+.055)/1.055)**2.4);return .2126*I+.7152*C+.0722*_},tt=m=>{const I=h.resolveColor(m),C=Ie([0,1,2].map(Q=>$e(Pe[Q],I[Q],I[3]))),_=Ie(Pe);return(Math.max(C,_)+.05)/(Math.min(C,_)+.05)},ue=m=>tt(xe)>=tt(m)?xe:m,Ue={x:0,v:0},Le={x:0,v:0},Xe={x:0,v:0},Be={x:0,v:0},Ke={x:0,v:0},Ee={x:0,v:0},_e={x:1,v:0},st=m=>{Ue.x=m.x,Le.x=m.y,Xe.x=m.w,Be.x=m.h,Ke.x=m.r??Math.min(m.w,m.h)/2,Ue.v=Le.v=Xe.v=Be.v=Ke.v=0},rt=m=>{if(m.length<2)return!1;const I=m.map(_=>_.y),C=Math.min(...m.map(_=>_.h));return Math.max(...I)-Math.min(...I)>C*.45},bt=(m,I,C,_,Q,re)=>{const ae=C.map(ke=>ke.x);if(rt(C)){const ke=C.map(me=>me.y);return{x:q(m,Math.min(...ae),Math.max(...ae)),y:q(I,Math.min(...ke),Math.max(...ke)),w:_.w,h:_.h,r:Q,rPx:re}}return{x:q(m,Math.min(...ae),Math.max(...ae)),y:_.y,w:_.w,h:_.h,r:Q,rPx:re}},ht=(m,I,C=F())=>{const _=rt(C);let Q=null,re=1/0;for(const ae of C){const ke=_?Math.hypot(ae.x-m,ae.y-I):Math.abs(ae.x-m)+Math.abs(ae.y-I)*4;ke<re&&(re=ke,Q=ae)}return Q},oe=()=>{b=!1,P=!1,Ee.x=Ee.v=0,Y=K=!1,_e.x=1,_e.v=0,$==null||$.cancel(),$=null,x.style.opacity="0",E&&(st(E),k(E)),delete i.dataset.glassTraveling,We.dirty=!0},so=()=>{b||!E||(st(E),b=!0,P=!1)},We={canvas:x,ctx:B,dirty:!1,visible:!1,step:(m,I)=>{if(!b||!E)return!1;if(I)return oe(),!1;let C=E;const _=V!==null||ee!==null;if(_){const Fe=F(),Je=V??Ue.x,Ft=ee??Le.x,Qe=ht(Je,Ft,Fe);Qe&&Fe.length&&(C=bt(Je,Ft,Fe,Qe,E.r,E.rPx))}else Y&&(C={x:Ue.x,y:Le.x,w:Xe.x,h:Be.x,r:E.r,rPx:E.rPx});const Q=E.h>=60,re=_?vo.drag:Q?Ln:vo.slide,ae=et(Ue,C.x,re,m),ke=et(Le,C.y,re,m),me=et(Xe,C.w,re,m),ft=et(Be,C.h,re,m),Ct=C.r!==null&&et(Ke,C.r,re,m),Ye=!_&&Math.hypot(Ue.x-C.x,Le.x-C.y)>Math.min(E.w,E.h)*.08,lt=Z||Ye||Y,Lt=et(Ee,lt?1:0,lt?vo.press:An,m),At=et(_e,K?0:1,vo.press,m);if(K&&_e.x<.02)return oe(),!1;const Mt=q(Ee.x),ct=.98;if(P)if(Y||K)x.style.opacity=String(ct),delete i.dataset.glassTraveling;else if(lt||Mt>=La)x.style.opacity=String(ct),S.style.opacity="0",i.dataset.glassTraveling="";else{const Fe=q(Mt/La),Je=Fe*Fe*(3-2*Fe);y(E),x.style.opacity=String(Je*ct),S.style.opacity=String(1-Je),Fe<.5&&delete i.dataset.glassTraveling}if(!lt&&!Z&&!Y&&Mt<.025&&!ae&&!ke)return oe(),!1;const gt=ae||ke||me||ft||Lt||Ct||At;return!gt&&!Z&&!Y&&oe(),gt},lens:()=>{if(!b||!E)return null;const m=q(_e.x,0,1.15);if(m<.02)return null;const I=q(Ee.x,0,1.12),C=q(Ee.x),_=0,Q=16,re=Math.max(E.h,Be.x),ae=Math.min(kn,14/Math.max(Xe.x,1)),ke=Math.min(Rn,14/Math.max(Be.x,1)),me=Math.min(Math.round(re*.28+6),24),ft=Math.min(Math.round(re*.9+8),46),Ct=i.getBoundingClientRect(),lt=Math.min(Be.x,54)/zo*m,Lt=1+ke*I,At=Xe.x/2*(1+ae*I)*m,Mt=Be.x/2*Lt*m,ct=$e(zo*.42,62*Mo,C),gt=E.r===null,Fe=gt?999:Math.min(Ke.x*Lt*m,At,Mt),Je=document.documentElement.classList.contains("dark");return{left:-Q,top:-me,width:i.offsetWidth+2*Q,height:i.offsetHeight+me+ft,unit:lt,cx:Q+Ue.x,cy:me+Le.x,hx:At,hy:Mt,radius:Fe,bodyX:0,bevel:gt?ct:Math.min(ct,Fe/lt*1.2),band:gt?void 0:ct*.35,shadow:.14*$e(.35,1,C),shadowSoftness:32*Mo*$e(.55,1,C),shadowOffset:18*Mo*$e(.45,1,C),strength:Math.max(.45,C),color:Te,surface:ne,edgeClear:0,border:Je?[1,1,1]:void 0,borderAlpha:Je?.32*Math.max(.35,C):0,borderWidth:1,tune:Je?{rim:1.65,fresnel:1.75,inner:.22,reflection:.18,caustic:.55,saturation:1.3}:{rim:1.15,fresnel:1.15,inner:.65,reflection:.65,caustic:.85},refraction:{paint:(Ft,Qe)=>{Ft.translate(Q,me),Qe.translate(Q,me),Pn(Ft,Qe,i,Q,me,ft,xe,ue,()=>{We.dirty=!0,h.wake()})},refract:$e(14,42,C)*Mo,magnify:.11*C,dispersion:.16*Math.max(.4,C),blurCenter:.25,blurEdge:2,frost:_},cursorLight:!0,pointerLight:!1,screenX:Ct.left+Ue.x,screenY:Ct.top+Le.x}},drawn:()=>{!b||P||(P=!0,x.style.opacity="0.98",!Y&&!K&&(S.style.opacity="0",E&&y(E),i.dataset.glassTraveling=""))},lost:()=>{window.clearTimeout(ie),window.clearTimeout(U),Z=!1,g=-1,V=ee=null,oe()}},ro=m=>{const I=document.documentElement.classList.contains("dark"),C=I?[.05,.05,.07]:[.95,.96,.98],_=h.resolveColor(wn(i.parentElement)),Q=Ie([_[0],_[1],_[2]]);ne=I||_[3]<.1||Q<.25?C:[_[0],_[1],_[2]];const re=h.resolveColor(getComputedStyle(S).backgroundColor);Te=re[3]>.02?mn(ne,[re[0],re[1],re[2]],re[3]):I?[.24,.25,.29]:[.96,.97,.99];const ae=getComputedStyle(i).backgroundColor,ke=getComputedStyle(i,"::before").backgroundColor,me=h.resolveColor(Pt(ae)?ae:ke);if(Pe=[$e(ne[0],me[0],me[3]),$e(ne[1],me[1],me[3]),$e(ne[2],me[2],me[3])],xe=I?"#ffffff":"#000000",!b&&!("glassTraveling"in i.dataset)){const ft=getComputedStyle(m).color;Pt(ft)&&(xe=ft)}},Ae=m=>{if(to(i)){N=!0,E=null,O=null,k(null),b&&oe();return}const I=E,C=O,_=X();if(!_){E=null,O=null,k(null);return}ro(_.el);const Q=_.box;if(!!I&&_.el===C&&Math.abs(Q.x-I.x)<1.5&&Math.abs(Q.y-I.y)<1.5&&Math.abs(Q.w-I.w)<1.5&&Math.abs(Q.h-I.h)<1.5&&Q.r===I.r){b||k(Q),N=!1;return}Y&&(Y=K=!1,window.clearTimeout(U),$==null||$.cancel(),$=null);const ae=C!==null&&_.el!==C;if(O=_.el,!m||!ae||W||N||!I||!We.visible||p.matches){E=Q,N=!1,b&&!Z?oe():k(Q);return}N=!1,so(),E=Q,h.wake()};c.current=Ae,Ae(!1);let it=0,dt=0,T=!1;const Ht=m=>m.clientX-i.getBoundingClientRect().left,io=m=>m.clientY-i.getBoundingClientRect().top,$t=()=>{if(ie=0,!Z||b||!E||!We.visible)return;const m=F();if(!m.length)return;const I=V??it,C=ee??dt,_=ht(I,C,m);_&&(st(bt(I,C,m,_,E.r,E.rPx)),_e.x=_e.v=0,Ee.x=1,Ee.v=0,Y=b=!0,P=!1,V=I,ee=C,$=S.animate([{opacity:getComputedStyle(S).opacity},{opacity:0}],{duration:120,easing:"ease-out",fill:"both"})??null,h.wake())},qe=()=>{U=0,!(!Y||Z)&&(K=!0,$==null||$.reverse(),h.wake())},Dt=m=>{if(m.pointerId!==g)return;const I=Ht(m),C=io(m);!T&&Math.hypot(I-it,C-dt)<4||(T=!0,V=I,ee=C,ie&&(window.clearTimeout(ie),$t()),h.wake())},ot=m=>{if(m.pointerId===g){if(g=-1,window.removeEventListener("pointermove",Dt),window.removeEventListener("pointerup",ot),window.removeEventListener("pointercancel",ot),window.clearTimeout(ie),ie=0,Z=!1,T&&(V!==null||ee!==null)&&m.type==="pointerup"){const I=ht(V??Ue.x,ee??Le.x),C=i.querySelector(e);I&&I.el!==C?(I.el.tagName==="BUTTON"?I.el:I.el.querySelector("button")??I.el).click():Y=!1}Y&&(m.type==="pointercancel"?qe():U=window.setTimeout(qe,Cn)),V=ee=null,h.wake()}},Ot=m=>{var re;if(W=!1,m.button!==0||g!==-1||p.matches||!E||!We.visible)return;const I=m.target instanceof Element?m.target:null;if(!I||I.closest('button[aria-haspopup], [aria-label="Open filter menu"], [data-radix-collection-item]'))return;const C=((re=F().find(ae=>ae.el.contains(I)))==null?void 0:re.el)??null;if(!C||C.matches(':disabled, [aria-disabled="true"], [data-disabled]'))return;window.clearTimeout(ie),window.clearTimeout(U),K&&oe(),Z=!0,g=m.pointerId,T=!1,it=Ht(m),dt=io(m);const _=i.querySelector(e);!b&&C!==_?ie=window.setTimeout($t,Bn):so(),window.addEventListener("pointermove",Dt),window.addEventListener("pointerup",ot),window.addEventListener("pointercancel",ot),h.wake()},vt=()=>{W=!0},lo=m=>{g!==-1&&m.preventDefault()};i.dataset.glassLensHost="",i.addEventListener("pointerdown",Ot),i.addEventListener("keydown",vt,{capture:!0}),i.addEventListener("dragstart",lo);const Bt=new IntersectionObserver(([m])=>{We.visible=m.isIntersecting,We.visible&&!b&&Ae(!1)});Bt.observe(i);let qt=0;const le=new ResizeObserver(()=>{window.clearTimeout(qt),qt=window.setTimeout(()=>{b||Ae(!1)},60)});le.observe(i);const he=new MutationObserver(()=>{requestAnimationFrame(()=>{if(!(!i.isConnected||to(i)))if(b){const m=i.querySelector(e);m&&ro(m),We.dirty=!0,h.wake()}else Ae(!1)})});he.observe(document.documentElement,{attributes:!0,attributeFilter:["class","data-preset","style"]});const Ge=new MutationObserver(()=>{to(i)?(N=!0,E=null,O=null,k(null),b&&oe()):N&&requestAnimationFrame(()=>{i.isConnected&&!to(i)&&Ae(!1)})});let yt=i.parentElement;for(;yt;)Ge.observe(yt,{attributes:!0,attributeFilter:["hidden","class","style"]}),yt=yt.parentElement;return h.add(We),()=>{h.remove(We),B.clearRect(0,0,x.width,x.height),Bt.disconnect(),le.disconnect(),he.disconnect(),Ge.disconnect(),window.clearTimeout(qt),window.clearTimeout(ie),window.clearTimeout(U),i.removeEventListener("pointerdown",Ot),i.removeEventListener("keydown",vt,{capture:!0}),i.removeEventListener("dragstart",lo),window.removeEventListener("pointermove",Dt),window.removeEventListener("pointerup",ot),window.removeEventListener("pointercancel",ot),$==null||$.cancel(),delete i.dataset.glassLensHost,delete i.dataset.glassTraveling,c.current=null}},[o,e]),Qt.useEffect(()=>{var i;(i=c.current)==null||i.call(c,!0)}),No.jsxs("span",{"aria-hidden":"true",className:"liquid-segment-thumb liquid-glass-lens-layer",children:[No.jsx("span",{ref:l,className:"liquid-segment-thumb-pill"}),No.jsx("canvas",{ref:d,tabIndex:-1,style:Fn})]})}export{Dn as LiquidSegmentGlassLens,Dn as default};
