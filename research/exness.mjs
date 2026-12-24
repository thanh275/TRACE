// Isolated one-shot preflight. Never imported by TRACE.app.
// Protocol: https://www.exness-api.com/trading/guides/code-examples
import {createHash, createPrivateKey, createPublicKey, sign, verify} from 'node:crypto';
import {get} from 'node:https';

export function signingKey(secret) {
  if (typeof secret !== 'string' || !/^[a-fA-F0-9]{128}$/.test(secret)) throw Error('FORMAT');
  const bytes=Buffer.from(secret,'hex');
  const der=Buffer.concat([Buffer.from('302e020100300506032b657004220420','hex'),bytes.subarray(0,32)]);
  try {
    const privateKey=createPrivateKey({key:der,format:'der',type:'pkcs8'});
    const publicJwk=createPublicKey(privateKey).export({format:'jwk'});
    if (publicJwk.x!==bytes.subarray(32).toString('base64url')) throw Error('MISMATCH');
    return privateKey;
  } finally {
    der.fill(0);
    bytes.fill(0);
  }
}

export function signedHeaders(key,api,path,timestamp=Date.now()) {
  const payload=Buffer.from(JSON.stringify({
    api_key:api,idempotency_key:'',timestamp,sign_version:1,method:'GET',path,
    body_hash:createHash('sha256').digest('base64url')
  }));
  return {
    'User-Agent':'TRACE-Mac/0.2', 'Accept':'application/json',
    'EXN-API-KEY':api, 'EXN-IDEMPOTENCY-KEY':'', 'EXN-TIMESTAMP':String(timestamp),
    'EXN-SIGN-VERSION':'1','EXN-DATA':payload.toString('base64url'),
    'EXN-SIGN':sign(null,payload,key).toString('base64url')
  };
}

// Only HTTPS origins under the provider's two DNS domains. No credentials, custom
// port, redirect, arbitrary path or HTTP proxy. An unfamiliar host needs review.
function accessHost(data,account) {
  if (data?.account_id!==account || typeof data.access_point!=='string') return;
  const match=/^https:\/\/((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+exness(?:-api)?\.com)(?::443)?\/?$/i.exec(data.access_point);
  if (match && match[1].length<=253) return match[1].toLowerCase();
}

function permitsConditions(rest) {
  if (!Array.isArray(rest?.methods)) return false;
  const method=rest.methods.filter(m=>m?.http_method==='GET' &&
    (m.path==='/v1/configuration/accounts/{account_id}/instruments/{instrument}/conditions' ||
     m.path==='/v1/configuration/accounts/:account_id/instruments/:instrument/conditions' ||
     (m.api_operation_id==='getInstrumentCondition' && !m.path)));
  const allows=(rate,used)=>Number.isSafeInteger(rate?.limit) && rate.limit>used &&
    Number.isFinite(rate.window_seconds) && rate.window_seconds>0;
  // Conservatively count both preceding reads in this one-shot run, even if
  // discovery is on a separate cluster. Other clients' consumption is unknown.
  return method.length===1 && allows(rest.global_account_rate,2) && allows(method[0].rate_limit,0);
}

// Keep only documented error categories. Never print raw error messages.
function denied(data,type) {
  if(type==='text/html') return 'HTML';
  if(type==='text/plain') return 'TEXT';
  if(type!=='application/json') return 'OTHER';
  if(data?.cloudflare_error===true && String(data.error_code)==='1010') return 'CF_1010';
  if(data?.code===1002 && data.error_message==='AUTH_PERMISSION_DENIED') return 'API_1002';
  if(data?.code===2001 && data.error_message==='ACCOUNT_DISABLED') return 'API_2001';
  if(data?.code===2002 && data.error_message==='ACCOUNT_CLOSE_ONLY') return 'API_2002';
  return 'JSON_OTHER';
}

function readJson(options) {
  return new Promise((resolve,reject)=>{
    const req=get({...options,agent:false,port:443,rejectUnauthorized:true,
      signal:AbortSignal.timeout(10000)},res=>{
      const status=res.statusCode;
      const ray=res.headers['cf-ray'];
      const edge=typeof ray==='string' && /^[0-9a-f]{16}(?:-[A-Z]{3})?$/.test(ray) ? ray : null;
      res.on('error',reject);
      const type=(res.headers['content-type']??'').split(';')[0].trim().toLowerCase();
      if (![200,403].includes(status) || type!=='application/json') {
        resolve({status,type,edge});
        res.destroy();
        return;
      }
      const chunks=[];
      let size=0;
      res.on('data',chunk=>{
        size+=chunk.length;
        if (size>1024*1024) {resolve({status,type,edge});res.destroy();return;}
        chunks.push(chunk);
      });
      res.on('end',()=>{
        try { resolve({status,type,edge,data:JSON.parse(Buffer.concat(chunks).toString('utf8'))}); }
        catch {resolve({status,type,edge});}
      });
    });
    req.on('error',reject);
  });
}

export async function check({mode,scope,eligibility,consent,account,api,secret},send=readJson,onEdge=()=>{}) {
  if (scope!=='DEMO' || !['LOCAL','CHECK'].includes(mode)) return 'STOP_SCOPE';
  if (mode==='CHECK' && (eligibility!=='FREE' || consent!=='XAUUSD')) return 'STOP_CONFIRM';
  let key;
  try {
    key=signingKey(secret);
    const probe=Buffer.from('TRACE local key validation only');
    if (!verify(null,probe,createPublicKey(key),sign(null,probe,key))) return 'KEY_REVIEW';
  } catch {return 'KEY_REVIEW';}
  if (mode==='LOCAL') return 'LOCAL_OK';
  if (typeof account!=='string' || !/^[1-9][0-9]{0,19}$/.test(account) ||
      BigInt(account)>18446744073709551615n || typeof api!=='string' ||
      !/^exnsk-[A-Za-z0-9_-]{8,256}$/.test(api)) return 'INPUT_REVIEW';

  let stage='DISCOVERY';
  const getAt=async(hostname,path)=>{
    const {status,type,data,edge}=await send({hostname,method:'GET',path,headers:signedHeaders(key,api,path)});
    if(status===403 && edge && !edge.includes(account) && !secret.includes(edge) && !api.includes(edge)) onEdge(edge);
    if(status===403 && type!==undefined) return {stop:stage+'_HTTP_403_'+denied(data,type)};
    if (status!==200 && Number.isInteger(status) && status>=100 && status<=599)
      return {stop:stage+'_HTTP_'+status};
    if (status!==200 || !data || typeof data!=='object' || Array.isArray(data) || data.error)
      return {stop:stage+'_REVIEW'};
    return {data};
  };
  try {
    const first=await getAt('api.exness.com','/v1/trading/access-point?account_id='+account);
    if(first.stop) return first.stop;
    const host=accessHost(first.data,account);
    if (!host) return 'DISCOVERY_REVIEW';
    const base='/v1/configuration/accounts/'+account;
    stage='LIMITS';
    const second=await getAt(host,base+'/limits');
    if(second.stop) return second.stop;
    if(!permitsConditions(second.data.limits?.rest)) return 'LIMITS_REVIEW';
    stage='CONDITIONS';
    const last=await getAt(host,base+'/instruments/XAUUSD/conditions');
    if(last.stop) return last.stop;
    const value=last.data;
    if (['instrument','symbol','name'].some(k=>k in value && value[k]!=='XAUUSD') ||
        !Number.isSafeInteger(value.point_digits) || value.point_digits<0) return 'CONDITIONS_REVIEW';
    return 'XAUUSD_CONDITIONS_OK';
  } catch {return stage+'_NETWORK';}
}
