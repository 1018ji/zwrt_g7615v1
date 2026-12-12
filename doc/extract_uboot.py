#!/usr/bin/env python3
"""从 g7615-install-uboot 安装器 ELF 中提取内嵌的 U-Boot uImage / payload。
用法: python3 -I extract_uboot.py <安装器> <输出目录> [设备mtd0导出文件]
有第三个参数时,会在设备 mtd0 导出里搜索该 uImage,做真机一致性验证。
"""
import sys, struct, zlib, re, os, hashlib

MAGIC = b'\x27\x05\x19\x56'

def extract(path, outdir):
    d = open(path, 'rb').read()
    results = []
    for m in re.finditer(re.escape(MAGIC), d):
        off = m.start()
        if off + 64 > len(d):
            continue
        magic, hcrc, t, size, load, ep, dcrc, os_, arch, typ, comp = struct.unpack('>IIIIIIIBBBB', d[off:off+32])
        name = d[off+32:off+64].rstrip(b'\0').decode('latin1')
        h = bytearray(d[off:off+64]); h[4:8] = b'\0' * 4
        body = d[off+64:off+64+size]
        # 必须头 CRC、数据 CRC 都通过且名称含 G7615,排除误匹配
        if zlib.crc32(bytes(h)) != hcrc or len(body) != size or zlib.crc32(body) != dcrc:
            continue
        if 'G7615' not in name:
            continue
        tag = name.replace('G7615-', '').replace('-OPEN', '')   # 如 M6.14
        uimg = d[off:off+64+size]
        os.makedirs(outdir, exist_ok=True)
        up = os.path.join(outdir, f'uboot-{tag}.uImage')
        pp = os.path.join(outdir, f'uboot-{tag}.payload.bin')
        open(up, 'wb').write(uimg); open(pp, 'wb').write(body)
        print(f'[{tag}] offset=0x{off:x} size={size} load=0x{load:x} name={name}')
        print(f'  uImage  {up} sha256={hashlib.sha256(uimg).hexdigest()}')
        print(f'  payload {pp} sha256={hashlib.sha256(body).hexdigest()}')
        results.append((tag, uimg))
    if not results:
        sys.exit('未找到有效 uImage')
    return results

if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    res = extract(sys.argv[1], sys.argv[2])
    if len(sys.argv) > 3:
        dev = open(sys.argv[3], 'rb').read()
        for tag, uimg in res:
            hits, s = [], 0
            while (s := dev.find(uimg, s)) >= 0:
                hits.append(hex(s)); s += 1
            print(f'真机验证 [{tag}]:', ('一致,位于 ' + ', '.join(hits)) if hits else '真机中未找到(不一致)')
