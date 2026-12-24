import {check} from '../research/exness.mjs';
const tty=process.stdin;
const write=s=>process.stdout.write(s);

// Keep every prompt private. Reject multi-line pastes instead of interpreting
// pasted text as a confirmation or as input for a different field.
function ask(prompt,max=256) {
  return new Promise((resolve,reject)=>{
    let value='';
    function finish(success) {
      tty.off('data',onData);
      tty.pause();
      write('\n');
      if(success) resolve(value);
      else reject(Error('STOP'));
    }
    function onData(chunk) {
      for (const [i,byte] of chunk.entries()) {
        if(byte===13 || byte===10) return finish(i===chunk.length-1);
        if(byte===8 || byte===127){value=value.slice(0,-1); continue;}
        if(byte<32 || byte>126 || value.length>=max) return finish(false);
        value+=String.fromCharCode(byte);
      }
    }
    tty.on('data',onData);
    tty.resume();
    write(prompt+' ');
  });
}
async function run() {
  write('TRACE · Exness Pro thử nghiệm · Mọi ô nhập đều ẩn. Ctrl+C để dừng.\n');
  write('1  Thử chữ ký tại máy, không kết nối (mặc định).\n');
  write('2  Kiểm tra Exness bằng tối đa 3 GET. Không lấy giá, không lưu, không đặt lệnh.\n');
  const choice=await ask('Chọn 1 hoặc 2 rồi nhấn Return.',1);
  if(!['','1','2'].includes(choice)) return 'CANCELLED';
  const mode=choice==='2'?'CHECK':'LOCAL';
  const scope=await ask('Nếu khóa chỉ có Giao dịch → Chỉ xem, chỉ một tài khoản thử nghiệm Pro, gõ DEMO.');
  if(scope!=='DEMO') return 'STOP_SCOPE';
  let eligibility,consent,account,api;
  if(mode==='CHECK'){
    eligibility=await ask('Chỉ gõ FREE khi đã xác nhận tài khoản đủ điều kiện, được phép gọi API này miễn phí. Nếu chưa rõ, nhấn Return để dừng.');
    if(eligibility!=='FREE') return 'STOP_CONFIRM';
    write('Gửi mã tài khoản thử nghiệm, API ID và chữ ký đến Exness để tra máy chủ, hạn mức và điều kiện mã vàng.\n');
    consent=await ask('Nếu đã đối chiếu đúng mã gốc và đồng ý kiểm tra ngay, gõ XAUUSD.');
    if(consent!=='XAUUSD') return 'STOP_CONFIRM';
    account=await ask('Số tài khoản thử nghiệm Pro, bỏ dấu #.',20);
    api=await ask('Khóa API của tài khoản thử nghiệm (bắt đầu bằng exnsk-).',262);
    if(!account || !api) return 'CANCELLED';
  }
  const secret=await ask('Khóa riêng do Exness tạo (Private key, 128 ký tự hex). Dán một dòng rồi nhấn Return.',128);
  if(!secret) return 'CANCELLED';
  return check({mode,scope,eligibility,consent,account,api,secret},undefined,
    ray=>write('Ray ID chỉ để cung cấp trực tiếp cho hỗ trợ Exness · '+ray+'\n'));
}
let code='CANCELLED';
if(!tty.isTTY || !process.stdout.isTTY || process.argv.length!==2) code='TERMINAL_ONLY';
else {
  try {
    tty.setRawMode(true);
    code=await run();
  } catch {code='CANCELLED';}
  finally {tty.pause();tty.setRawMode(false);}
}
if(code==='LOCAL_OK') write('Chữ ký tại máy hợp lệ. Chưa xác thực với Exness.\n');
else if(code==='XAUUSD_CONDITIONS_OK') write('Đã đọc được điều kiện XAUUSD. Chưa thử luồng giá hay lịch sử.\n');
else if(code==='KEY_REVIEW') write('Kiểm tra lại khóa riêng. Chỉ hỗ trợ dạng hex do Exness tạo.\n');
else if(code.includes('_HTTP_403')) {
  write('UTC trên Mac · '+new Date().toISOString()+' · Không tự thử lại.\n');
  if(code.endsWith('_API_1002')) write('Exness từ chối quyền. Kiểm tra tài khoản liên kết, IP cho phép và quyền Chỉ xem.\n');
  else if(code.endsWith('_CF_1010')) write('Cloudflare 1010. Dừng và liên hệ hỗ trợ Exness.\n');
  else if(/_(HTML|TEXT)$/.test(code)) write('Phản hồi dạng văn bản hoặc HTML. Chưa thể kết luận về khóa.\n');
  else write('Hãy hỏi Exness về phản hồi 403. Không gửi khóa, chữ ký hoặc tài khoản vào chat.\n');
}
else write('Đã dừng. Không tự thử lại. Xem hướng dẫn theo mã bên dưới.\n');
write('TRACE_EXNESS='+code+'\n');
process.exitCode=code.endsWith('_OK')?0:1;
