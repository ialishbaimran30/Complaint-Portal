import { useEffect, useRef, useState } from 'react';
const KEY='univoice-assistant-position-v1';

export default function useDraggableLauncher(button) {
  const [position,setPosition]=useState(()=>{
    try {const value=JSON.parse(window.localStorage.getItem(KEY));if(Number.isFinite(value?.x)&&Number.isFinite(value?.y))return value;}catch{/* default below */}
    return {x:Math.max(8,window.innerWidth-205),y:Math.max(8,window.innerHeight-68)};
  });
  const drag=useRef(null),suppress=useRef(false),latest=useRef(position);
  function clamp(value) {
    const rect=button.current?.getBoundingClientRect();
    return {x:Math.min(Math.max(8,value.x),Math.max(8,window.innerWidth-(rect?.width||185)-8)),
      y:Math.min(Math.max(8,value.y),Math.max(8,window.innerHeight-(rect?.height||44)-8))};
  }
  useEffect(()=>{
    function constrain(){setPosition(value=>{
      const rect=button.current?.getBoundingClientRect();
      const next={x:Math.min(Math.max(8,value.x),Math.max(8,window.innerWidth-(rect?.width||185)-8)),
        y:Math.min(Math.max(8,value.y),Math.max(8,window.innerHeight-(rect?.height||44)-8))};
      latest.current=next;return next;
    });}
    constrain();window.addEventListener('resize',constrain);window.addEventListener('orientationchange',constrain);
    return()=>{window.removeEventListener('resize',constrain);window.removeEventListener('orientationchange',constrain);};
  },[button]);
  const handlers={
    onPointerDown(event){
      if(event.button!==0 && event.pointerType!=='touch')return;
      suppress.current=false;drag.current={id:event.pointerId,x:event.clientX,y:event.clientY,start:latest.current,moved:false};
      event.currentTarget.setPointerCapture?.(event.pointerId);
    },
    onPointerMove(event){
      const value=drag.current;if(!value || value.id!==event.pointerId)return;
      const dx=event.clientX-value.x,dy=event.clientY-value.y;
      if(!value.moved && Math.hypot(dx,dy)<6)return;
      value.moved=true;event.preventDefault();
      const next=clamp({x:value.start.x+dx,y:value.start.y+dy});latest.current=next;setPosition(next);
    },
    onPointerUp(event){
      const value=drag.current;if(!value || value.id!==event.pointerId)return;
      suppress.current=value.moved;
      if(value.moved){try{window.localStorage.setItem(KEY,JSON.stringify(latest.current));}catch{/* bounds still work */}}
      drag.current=null;
      if(event.currentTarget.hasPointerCapture?.(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);
    },
    onPointerCancel(){drag.current=null;suppress.current=false;},
    onKeyDown(event){if(event.key==='Enter'||event.key===' ')suppress.current=false;}
  };
  function allowClick(){if(suppress.current){suppress.current=false;return false;}return true;}
  const width=Math.min(430,window.innerWidth-24),height=Math.min(700,window.innerHeight-100);
  const panel={position:'fixed',left:Math.min(Math.max(12,position.x),Math.max(12,window.innerWidth-width-12)),
    top:Math.min(Math.max(12,position.y-height-10),Math.max(12,window.innerHeight-height-12)),bottom:'auto',right:'auto'};
  return {style:{left:position.x,top:position.y,right:'auto',bottom:'auto'},panel,handlers,allowClick};
}

