import { useEffect, useRef, useState } from 'react';
import { APIError } from './client';
export function useResource<T>(key:string,load:(signal:AbortSignal)=>Promise<T>){
 const loader=useRef(load);loader.current=load;
 const [attempt,setAttempt]=useState(0);
 const [state,setState]=useState<{key:string,data?:T,error?:Error}>({key:''});
 useEffect(()=>{let live=true;const controller=new AbortController();setState({key});loader.current(controller.signal).then(data=>{if(live)setState({key,data});}).catch(error=>{if(live&&!controller.signal.aborted)setState({key,error:error instanceof Error?error:new APIError('invalid_response',503)});});return()=>{live=false;controller.abort();};},[key,attempt]);
 return {...(state.key===key?state:{}),loading:state.key!==key||(!state.data&&!state.error),retry:()=>setAttempt(v=>v+1)};
}
