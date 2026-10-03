export default async function teardown(){await fetch('http://127.0.0.1:8081/__test__/shutdown',{method:'POST'}).catch(()=>{});await new Promise(resolve=>setTimeout(resolve,1000));}
