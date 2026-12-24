import test from 'node:test';
import assert from 'node:assert/strict';
import {generateKeyPairSync, verify} from 'node:crypto';
import {check, signedHeaders, signingKey} from '../../research/exness.mjs';

const {privateKey, publicKey} = generateKeyPairSync('ed25519');
const jwk = privateKey.export({format:'jwk'});
const hex = [jwk.d,jwk.x].map(v=>Buffer.from(v,'base64url').toString('hex')).join('');
const input = {mode:'CHECK', secret:hex, api:'exnsk-synthetic-example', account:'123456',
  scope:'DEMO', eligibility:'FREE', consent:'XAUUSD'};
const server = 'https://ap-test.exness.com';
const rate = {limit:5, window_seconds:60};
const prefix = '/v1/configuration/accounts/';
const template = prefix+'{account_id}/instruments/{instrument}/conditions';
const rest = {global_account_rate:rate, methods:[{path:template,http_method:'GET',rate_limit:rate}]};
const routes = [{access_point:server,account_id:input.account},{limits:{rest}},{point_digits:3}];
function scenario(overrides={}, responses=routes) {
  const calls=[];
  const run=check({...input,...overrides},async req=>{
    calls.push(req);
    const r=responses[calls.length-1];
    if(r instanceof Error) throw r;
    if(typeof r==='number') return {status:r};
    return {status:200,data:r};
  });
  return run.then(result=>({result,calls}));
}
test('Exness published Ed25519 interoperability vector',()=>{
  // Public fixture in Exness Code Examples, never used by the interactive program.
  const vector='9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60'
    +'d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a';
  const h=signedHeaders(signingKey(vector),input.api,'/v1/trading/access-point?account_id=123456',1773656070123);
  assert.equal(h['EXN-SIGN'],'l-H_Acia8YoTjKFMg-3fon3NOEX8TalNVA7c01DQ9dHb7pVBJC4y06qC-DbpETzh1KToiOprqEV6uzN3t69ICQ');
});
test('offline key check, no account or API identifier',async()=>{
  assert.deepEqual(await scenario({mode:'LOCAL',api:'',account:''}),{calls:[],result:'LOCAL_OK'});
});
test('no calls on missing consent, wrong scope, paid, invalid IDs or malformed secrets',async()=>{
  for(const patch of [{mode:''},{scope:'FULL'},{scope:'MIXED'},{eligibility:'UNKNOWN'},
    {eligibility:'PAID'},{consent:'XAUUSDm'},{account:'18446744073709551616'},{account:'0'},
    {account:'123&all'},{api:'abc'},{api:hex},{api:input.api+'\r\nbad'},
    {secret:'ab'},{secret:hex.slice(0,64)+'00'.repeat(32)}]){
    const {calls,result}=await scenario(patch);
    assert.equal(calls.length,0);
    assert.ok(!result.endsWith('_OK'));
  }
});
test('only three signed GETs, one symbol, fresh headers, no secret on wire',async()=>{
  const {calls,result}=await scenario();
  assert.equal(result,'XAUUSD_CONDITIONS_OK');
  assert.deepEqual(calls.map(({hostname,path,method})=>[hostname,path,method]),[
    ['api.exness.com','/v1/trading/access-point?account_id=123456','GET'],
    ['ap-test.exness.com',prefix+'123456/limits','GET'],
    ['ap-test.exness.com',prefix+'123456/instruments/XAUUSD/conditions','GET']]);
  for (const {headers:h,path} of calls) {
    const data=Buffer.from(h['EXN-DATA'],'base64url');
    assert.equal(h['EXN-IDEMPOTENCY-KEY'],'');
    assert.equal(h['EXN-SIGN-VERSION'],'1');
    assert.equal(JSON.parse(data).path,path);
    assert.equal(JSON.parse(data).timestamp,Number(h['EXN-TIMESTAMP']));
    assert.equal(verify(null,data,publicKey,Buffer.from(h['EXN-SIGN'],'base64url')),true);
    assert.ok(!JSON.stringify(h).includes(hex));
  }
});
test('reject unsafe or mismatched discovery before second request',async()=>{
  for(const access_point of ['http://ap.exness.com','https://exness.com.bad.example','https://badexness.com',
    server+':8080',server+'/trades',server+'?a',server+'@invalid.test','https://127.0.0.1',server+'#',null]){
    const {calls,result}=await scenario({},[{access_point,account_id:input.account}]);
    assert.equal(calls.length,1);
    assert.equal(result,'DISCOVERY_REVIEW');
  }
  assert.equal((await scenario({},[{...routes[0],account_id:'999'}])).calls.length,1);
});
test('limits must permit the next exact operation',async()=>{
  for(const r of [{}, {...rest,global_account_rate:{...rate,limit:1}}, {...rest,methods:[]},
    ...[{http_method:'POST'},{path:'/'},{rate_limit:{...rate,limit:0}},{rate_limit:{...rate,window_seconds:-1}}]
        .map(change=>({...rest,methods:[{...rest.methods[0],...change}]}))]){
    const {result,calls}=await scenario({},[routes[0],{limits:{rest:r}}]);
    assert.equal(calls.length,2);
    assert.equal(result,'LIMITS_REVIEW');
  }
});
test('stop on redirects, denial, throttling, timeouts or invalid bodies, redact output',async()=>{
  for(let i=0;i<3;i++){
    for(const failure of [301,307,400,401,403,404,429,503,new Error(hex),null,{error:input.api},'html']){
      const {result,calls}=await scenario({},[...routes.slice(0,i),failure]);
      assert.equal(calls.length,i+1);
      assert.match(result,/^(DISCOVERY|LIMITS|CONDITIONS)_(REVIEW|HTTP_[0-9]{3}|NETWORK)$/);
    }
  }
  for(const data of [{instrument:'BTCUSD',point_digits:2},{point_digits:-1},{point_digits:3,error:'bad'}]){
    assert.equal((await scenario({},[...routes.slice(0,2),data])).result,'CONDITIONS_REVIEW');
  }
});

test('HTTPS transport stops after redirects, oversized responses or malformed JSON',async t=>{
  const {default:https}=await import('node:https');
  const {syncBuiltinESMExports}=await import('node:module');
  const {PassThrough}=await import('node:stream');
  let reply;
  const transport=t.mock.method(https,'get',(opts,cb)=>{
    const res=new PassThrough();
    res.headers={'content-type':reply.type??'application/json',location:'https://example.invalid','cf-ray':reply.ray??hex};
    res.statusCode=reply.status;
    queueMicrotask(()=>{cb(res);res.end(reply.body);});
    return new PassThrough();
  });
  syncBuiltinESMExports();
  try {
    for(const r of [
      {status:302,body:'{}',expect:'DISCOVERY_HTTP_302'},
      {status:403,type:'text/html',body:'<html>Denied</html>',expect:'DISCOVERY_HTTP_403_HTML'},
      {status:403,type:'text/plain',body:hex,expect:'DISCOVERY_HTTP_403_TEXT'},
      {status:403,type:'application/json; charset=utf-8',body:JSON.stringify({code:1002,error_message:'AUTH_PERMISSION_DENIED',detail:hex}),expect:'DISCOVERY_HTTP_403_API_1002'},
      {status:403,ray:'abcdef9876543210-XYZ',body:JSON.stringify({cloudflare_error:true,error_code:1010}),expect:'DISCOVERY_HTTP_403_CF_1010'},
      {status:403,body:JSON.stringify({error_message:hex,code:1002}),expect:'DISCOVERY_HTTP_403_JSON_OTHER'},
      {status:403,body:JSON.stringify({error_message:'ACCOUNT_DISABLED',code:2001}),expect:'DISCOVERY_HTTP_403_API_2001'},
      {status:403,body:JSON.stringify({error_message:'ACCOUNT_CLOSE_ONLY',code:2002}),expect:'DISCOVERY_HTTP_403_API_2002'},
      {status:403,body:'{',expect:'DISCOVERY_HTTP_403_JSON_OTHER'},
      {status:200,type:'text/html',body:'not json',expect:'DISCOVERY_REVIEW'},
      {status:200,body:'{',expect:'DISCOVERY_REVIEW'},
      {status:200,body:'x'.repeat(1024*1024+1),expect:'DISCOVERY_REVIEW'}
    ]){
      reply=r;
      const count=transport.mock.callCount();
      const seen=[];
      assert.equal(await check(input,undefined,ray=>seen.push(ray)),r.expect);
      assert.deepEqual(seen,r.ray?[r.ray]:[]);
      assert.equal(transport.mock.callCount(),count+1);
      const opts=transport.mock.calls.at(-1).arguments[0];
      assert.equal(opts.headers['User-Agent'],'TRACE-Mac/0.2');
      assert.equal(opts.headers['EXN-IDEMPOTENCY-KEY'],'');
      assert.equal(Buffer.from(opts.headers['EXN-DATA'],'base64url').toString().includes('TRACE-Mac'),false);
      assert.equal(opts.hostname,'api.exness.com');
      assert.equal(opts.port,443);
      assert.equal(opts.rejectUnauthorized,true);
      assert.equal(opts.agent,false);
      assert.equal(opts.signal instanceof AbortSignal,true);
    }
  }finally{
    transport.mock.restore();
    syncBuiltinESMExports();
  }
});
