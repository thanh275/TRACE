#!/usr/bin/env python3
"""Tra cứu trí nhớ dự án bằng Python chuẩn, chỉ đọc tệp."""
import argparse
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
def fold(txt):
    return "".join(c for c in unicodedata.normalize("NFD", txt.lower().replace("đ", "d"))
                   if not unicodedata.combining(c))

def load():
    entries, issues = {}, []
    for path in sorted((ROOT / "QUYET_DINH").glob("*.md")):
        group = re.fullmatch(r"(\d+)-(\d+)", path.stem)
        if not group:
            issues.append(f"Tên tệp cần có dạng 01-10.md: {path.name}")
            continue
        lo, hi = map(int, group.groups())
        if lo < 1 or hi < lo:
            issues.append(f"Khoảng sai {path.name}")
            continue
        seen = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not re.match(r"^\|\s*\d", line):
                continue
            parts = [p.strip() for p in line.strip("|").split("|")]
            if len(parts) != 3 or not re.fullmatch(r"\d{2,}[A-Z]?", parts[0]):
                issues.append(f"Sai định dạng {path.name} {line}")
                continue
            code, status, body = parts
            n = int(re.match(r"\d+", code)[0])
            if status not in ("ĐÃ DUYỆT", "THIẾU NGHĨA", "CHỜ", "NGOÀI PHẠM VI") or not body or (status not in ("CHỜ","NGOÀI PHẠM VI") and code[-1].isdigit()):
                issues.append(f"Xem lại {path.name} {code}")
            if n in entries:
                issues.append(f"Trùng số {n}")
            entries[n] = (code, status, body, path.name)
            seen.append(n)
        if seen != list(range(lo, hi+1)):
            issues.append(f"Thiếu, thừa hoặc sai thứ tự mã trong {path.name}")
    if not entries or sorted(entries) != list(range(1, max(entries)+1)):
        issues.append("Thiếu dãy quyết định")
    return entries, issues

def check(entries, issues):
    root_file = ROOT.parent / "AGENTS.md"
    for name in ("00_DOC_TRUOC.md","01_LUAT.md","02_HUONG_DAN.md","03_BAN_DO.md","MAU_BAN_GIAO.md"):
        if not (ROOT / name).is_file():
            issues.append("Thiếu " + name)
    if not root_file.is_file():
        issues.append("Thiếu AGENTS.md")
    else:
        for p in [root_file, *ROOT.rglob("*.md")]:
            for link in re.findall(r"\]\(([^)]+)\)", p.read_text(encoding="utf-8")):
                if link.startswith(("https:", "http:", "#", "mailto:")):
                    continue
                target = (p.parent / link.split("#")[0]).resolve()
                if not target.is_file():
                    issues.append(f"Liên kết thiếu {p.name} → {link}")
    if (ROOT / "03_BAN_DO.md").is_file():
        idx = (ROOT / "03_BAN_DO.md").read_text(encoding="utf-8")
        for folder in ("NGUON", "QUYET_DINH", "BAN_MAU"):
            for p in (ROOT / folder).glob("*"):
                if p.suffix in (".md", ".html") and str(p.relative_to(ROOT)) not in idx:
                    issues.append(f"Thiếu trong bản đồ {p.name}")
    known = [x[0] for x in entries.values() if x[1] == "THIẾU NGHĨA"]
    print(f"{len(entries)} mã trong sổ. Thiếu nghĩa: {', '.join(known) or 'không'}.")
    if issues:
        raise SystemExit("\n".join(issues))
    print("OK · Dãy mã, trạng thái, tệp và liên kết cục bộ. Chưa kiểm tra nội dung quyết định bằng máy.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ma", nargs="*")
    parser.add_argument("--tim", help="Từ khóa có dấu hoặc không dấu")
    parser.add_argument("--check",action="store_true")
    args = parser.parse_args()
    entries, issues = load()
    if args.check:
        check(entries, issues)
        return
    if issues:
        raise SystemExit("\n".join(issues))
    if not (args.ma or args.tim):
        print((ROOT / "00_DOC_TRUOC.md").read_text(encoding="utf-8"))
        return
    hits = []
    for token in args.ma:
        match = re.fullmatch(r"(\d+)([A-Z]?)",token.upper())
        if not match or int(match[1]) not in entries:
            raise SystemExit(f"Chưa có {token} trong sổ. Kiểm tra mục đang chờ ở 00_DOC_TRUOC.md.")
        row = entries[int(match[1])]
        if match[2] and not row[0].endswith(match[2]):
            raise SystemExit(f"{token} không khớp. Sổ ghi {row[0]}.")
        hits.append(row)
    if args.tim:
        hits.extend(row for row in entries.values() if fold(args.tim) in fold(" ".join(row[:3])))
    if not hits:
        raise SystemExit("Không có kết quả, hãy thử từ khóa khác.")
    for code, status, body, name in dict.fromkeys(hits):
        print(f"{code} · {status} · {name}\n{body}\n")

if __name__ == "__main__":
    main()
