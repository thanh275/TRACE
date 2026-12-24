//! macOS resident memory of the host and its own writer only.
#[link(name = "proc")]
extern "C" {
    fn proc_pidinfo(pid: i32, flavor: i32, arg: u64, buf: *mut std::ffi::c_void, size: i32) -> i32;
}
pub fn rss(pid: u32) -> Option<u64> {
    // macOS SDK: struct proc_taskinfo = 6 u64 + 12 i32. pti_resident_size is field two.
    let mut info = [0u64; 12];
    let size = std::mem::size_of_val(&info) as i32;
    let bytes = unsafe { proc_pidinfo(pid as i32, 4, 0, info.as_mut_ptr().cast(), size) };
    (bytes == size).then_some(info[1])
}
