# G7615 V1 不死 U-Boot 安装器笔记

整理日期:2026-12-12

## 1. 文件说明

| 文件 | 说明 |
|---|---|
| `Downloads/g7615-install-uboot-20261210` | 新版安装器,ARM64 静态链接 ELF,约 970 KB,内嵌 M6.14 |
| `Downloads/g7615/g7615-install-uboot` | 旧版安装器,大小相同,内嵌 M6.13 |
| `Downloads/g7615/闪存/` | 设备 flash 分区备份(含 `mtd1_u-boot.bin` 3MiB,附 `MD5SUMS`) |
| `Downloads/uboot-extracted/` | 从两个安装器提取出的 U-Boot 镜像 |

安装器自述:`G7615 V1 One-Command Dual-Slot Undying U-Boot Installer`。
它会写 mtd,写前备份到 `/tmp/mtd1-stock-backup.bin`,失败可回滚并校验 sha256。
写入前要求 mtd 几何参数、Stage 1/2 U-Boot 特征和 ADRP+ADD 指令都符合预期,否则 `REFUSED`。

## 2. 提取出的镜像

位置:`~/Downloads/uboot-extracted/`

| 文件 | 版本 | 大小 | sha256 |
|---|---|---|---|
| `uboot-M6.14-20261210.uImage` | U-Boot 2025.01-dirty,2026-12-10 14:36,名称 `G7615-M6.14-OPEN` | 260976 | `a37e5d3ffda616d4f14326785befa0c462517f7ab30ab7282725750a90b3661a` |
| `uboot-M6.14-20261210.payload.bin` | 同上,去掉 64 字节头 | 260912 | `97d3806bcffb9926193bf9e2188caf2801c569b5f6d793d0fdceb3b92559d02f` |
| `uboot-M6.13-20261206.uImage` | U-Boot 2025.01,2026-12-06 15:35,名称 `G7615-M6.13-OPEN` | 260896 | `652d5d374688176b6600734b042679517ba743da5fd42f79bc0ee766f481c05b` |
| `uboot-M6.13-20261206.payload.bin` | 同上,去掉头 | 260832 | `5d8e35bf8604749ef1f0ef46d1928c8790a66fbb658971f40516a6f3661e09f9` |

uImage 参数:加载地址/入口 `0x81000000`,未压缩,os=17,arch=22(ARM64),type=1。
头 CRC 与数据 CRC 均已校验通过。
在安装器内的偏移:M6.14 在 `0x76d70`,M6.13 在 `0x77c94`。

**注意:** 恢复中心网页必须上传带头的 `.uImage`。
上传 `.payload.bin` 会报 `not a uImage (magic=0x0a000014, expect 0x27051956)`。
`0x0a000014` 就是 payload 开头的 ARM64 跳转指令,不是 uImage 头。

## 3. M6.13 与 M6.14 的差异

- 镜像名 M6.13 → M6.14。
- payload 多 80 字节(20 条 ARM64 指令),代码里有分散的小补丁,未反汇编确认具体逻辑。
- 版本字符串多了 `-dirty`,说明是在有未提交修改的源码上编译的。
- 恢复中心网页只有标题从 M6.13 变成 M6.14,其余无差别。

## 4. 设备 flash 布局(系统运行时)

通过 SSH(`root@192.168.1.1`)读取的 `/proc/mtd`:

```
mtd0: 00300000 "u-boot"        (3 MiB)
mtd1: 00200000 "others"
mtd2: 00400000 "parameter tags"
mtd3: 00400000 "wlan"
mtd4: 00800000 "usercfg"
mtd5: 00200000 "dbus"
mtd6: 03000000 "oem_kernel1"
mtd7: 03000000 "oem_kernel2"
mtd8: 00800000 "kernel"
mtd9: 08000000 "ubi"
mtd10: 00100000 "bbt_reserved"
```

注意:这个布局里 U-Boot 是 `mtd0`。
但安装器字符串里写的是 `mtd0` = 256MiB 整片、`mtd1` = 3MiB U-Boot,和这个布局**对不上**。
这是推测的"安装器无法直接运行"的原因,未实际运行验证。

### mtd0(U-Boot 分区)内容

- 原厂 `U-Boot 2016.01-rc3 (Aug 18 2023)` 位于 `0x77298`、`0x2801fc`。
- 双槽 uImage:**槽 A 在 `0x1c0000`,槽 B 在 `0x220000`**。
- 每个槽大小 256 KiB(0x40000,含擦除块补齐)。

## 5. 刷入步骤(恢复中心网页,成功案例)

设备在 U-Boot 恢复模式,IP `192.168.113.1`(只开 80 端口,不开 SSH)。

1. 标签"2. 上传 / 试跑 / 刷写 & 擦除"。
2. 步骤 1 选择 `uboot-M6.14-20261210.uImage`,点"上传到 RAM"。
3. 检查返回的 `size`(260976)和 sha256(`a37e5d3f…`)。
4. "高级:双槽安全升级不死 U-Boot",升级槽位选"双槽交替(先B后A)",点"升级不死 U-Boot"。

成功返回:

```json
{"ok":true,"slot":"both","slot_b_ok":true,"slot_a_ok":true,"lan_ip":"192.168.113.1",
 "name":"G7615-M6.14-OPEN","bytes":262144,"data_crc32":"0x1f127ace","ms":215,
 "sha256":"a37e5d3ffda616d4f14326785befa0c462517f7ab30ab7282725750a90b3661a"}
```

## 6. 验证方法

刷入前,设备上的 U-Boot 与 M6.13 逐字节一致(槽 A、B 均匹配),不是 M6.14。
刷入后,系统启动并 SSH 回读,两个槽均为 M6.14,**已验证**(结果见第 8 节末尾)。

复查命令:系统启动后 SSH 执行,两个槽应都得到 M6.14 的 sha256:

```sh
dd if=/dev/mtd0 bs=1 skip=$((0x1c0000)) count=260976 2>/dev/null | sha256sum
dd if=/dev/mtd0 bs=1 skip=$((0x220000)) count=260976 2>/dev/null | sha256sum
# 期望 a37e5d3ffda616d4f14326785befa0c462517f7ab30ab7282725750a90b3661a
```

也可以在本机整体导出后搜索:

```sh
ssh root@192.168.1.1 'dd if=/dev/mtd0 2>/dev/null' > after_mtd0.bin
```

## 7. 注意事项

- 刷写操作有风险,先确认原厂备份完好(`闪存/MD5SUMS` 可校验)。
- 双槽升级只写 `0x1c0000` / `0x220000`,强制校验 uImage CRC32,先写 B 后写 A,中间失败时另一槽仍可用。
- 恢复中心网页要求带头的 uImage,不接受裸 payload。
- 本笔记中的提取和对比未在设备上运行过安装器本体。

## 8. 如何提取 U-Boot 镜像(uImage / payload)

安装器是静态链接的 ARM64 ELF,U-Boot 是以明文 uImage 形式直接嵌在文件里的(未压缩、未加密),不需要运行它。
脚本:同目录 `extract_uboot.py`(已实测)。

### 原理

1. 在安装器里搜索 uImage 魔数 `27 05 19 56`。
2. 按 64 字节 uImage 头(大端)解析:`magic, hcrc, time, size, load, ep, dcrc, os, arch, type, comp, name[32]`。
3. 校验:头 CRC32(把 hcrc 字段清零后计算)、数据 CRC32 都必须通过,镜像名含 `G7615`,以排除误匹配。
4. 截取 `[off, off+64+size)` 得到 **`.uImage`**(带头,恢复中心网页要的就是这个)。
5. 截取 `[off+64, off+64+size)` 得到 **`.payload.bin`**(裸镜像,以 ARM64 `b` 指令 `0a 00 00 14` 开头)。

### 用法

```sh
# 安全起见:拷到新建的空目录里处理,用 -I 隔离模式运行 Python,不要执行安装器本体
python3 -I extract_uboot.py <安装器> <输出目录> [设备mtd0导出文件]
```

### 新旧两个版本都要提取,并做真机验证

目的:确认"旧版(M6.13)的提取结果与当前真机里的 U-Boot 逐字节一致",以证明提取方法正确;新版则作为待刷入镜像。

```sh
D=~/Downloads

# 1. 导出真机 U-Boot 分区(只读,系统运行状态下;U-Boot 是 mtd0)
ssh root@192.168.1.1 'dd if=/dev/mtd0 2>/dev/null' > /tmp/dev_mtd0.bin

# 2. 旧版 M6.13 + 真机验证(必须显示"一致")
python3 -I extract_uboot.py $D/g7615/g7615-install-uboot /tmp/uboot/old /tmp/dev_mtd0.bin

# 3. 新版 M6.14(刷入前真机里找不到;刷入后应显示"一致")
python3 -I extract_uboot.py $D/g7615-install-uboot-20261210 /tmp/uboot/new /tmp/dev_mtd0.bin
```

### 实测结果(2026-12-12,刷入前)

| 版本 | 安装器内偏移 | 真机验证 |
|---|---|---|
| M6.13 | `0x77c94` | **一致**,位于真机 mtd0 的 `0x1c0000`、`0x220000`(槽 A、B 均匹配) |
| M6.14 | `0x76d70` | 真机中未找到(刷入前预期如此) |

提取结果的 sha256:

- M6.13 uImage `652d5d37…c05b`,payload `5d8e35bf…09f9`
- M6.14 uImage `a37e5d3f…0b3661a`,payload `97d3806b…d02f`(完整值见第 2 节)

### 验证标准

- 旧版 M6.13 必须在真机两个槽中都显示"一致",否则说明提取或导出有误,不要继续刷。
- 刷入 M6.14 后重新导出 mtd0 并再跑一次第 3 步,应在 `0x1c0000`、`0x220000` 都显示"一致"。
- 只能整体字节比较 uImage,不能只比较 payload 的哈希,因为真机里存的是带头的 uImage。

### 刷入后真机验证(2026-12-12,已完成)

系统启动后用 SSH 只读导出 `/dev/mtd0`(3 MiB)并运行 `extract_uboot.py` 比对:

| 版本 | 结果 |
|---|---|
| M6.14 | **一致**,`0x1c0000`(槽 A)、`0x220000`(槽 B)均逐字节匹配 |
| M6.13 | 真机中已找不到,旧版被完全替换 |

升级选项"双槽交替(先B后A)"的结果是两个槽**都**变成新版,不是一新一旧;
先写 B 后写 A 的目的只是写入过程中断电时总有一个槽还是完整的。
