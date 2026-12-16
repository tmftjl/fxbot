import{c as r}from"./index-BXIebJnV.js";/**
 * @license lucide-react v0.462.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */const l=r("Copy",[["rect",{width:"14",height:"14",x:"8",y:"8",rx:"2",ry:"2",key:"17jyea"}],["path",{d:"M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2",key:"zix9uf"}]]);async function i(o){var n;if((n=navigator.clipboard)!=null&&n.writeText&&window.isSecureContext)try{return await navigator.clipboard.writeText(o),!0}catch{}const t=document.activeElement instanceof HTMLElement?document.activeElement:null,c=(t==null?void 0:t.closest('[role="dialog"], [role="alertdialog"], [data-radix-popper-content-wrapper]'))??document.body,e=document.createElement("textarea");e.value=o,e.setAttribute("readonly",""),e.style.position="fixed",e.style.left="-9999px",e.style.top="-9999px",e.style.opacity="0",c.appendChild(e);try{return e.focus({preventScroll:!0}),e.select(),e.setSelectionRange(0,o.length),document.execCommand("copy")}catch{return!1}finally{c.removeChild(e),t==null||t.focus({preventScroll:!0})}}export{l as C,i as c};
