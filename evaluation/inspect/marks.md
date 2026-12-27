# 文件标识和内容凭证：和参考工具逐个对照

手机端 `android/core/inspect` 的 `file` 包自己解析文件，读出国家标准的 AI 标识、内容凭证（C2PA）、IPTC 来源类型和生成工具留下的记录，不用第三方库，不联网。这里拿公开的真实文件，逐个和几种参考工具比过，也写明哪些只用自造文件测过，哪些还不会读。

对照在 2026-12-27 做，用的是电脑上的 Java，跑的是同一份代码，没有在手机上逐个重跑。

## 结果

| 比什么 | 个数 | 结果 |
|---|---|---|
| 去掉内容相同的，一共多少个真实文件 | 386 | 全部读完，没有一个让解析出错退出 |
| 带内容凭证的：签名、说明、文件内容三项 | 61 | 56 个和官方工具 c2patool 0.27.23 完全一致，5 个不一致，原因见下 |
| 签名证书在不在官方信任名单、时间戳可不可信 | 60 | 名单 60 个一致；时间戳 25 个一致，35 个我们更严，原因见下 |
| 带标识或生成工具记录的 | 179 | 149 个和应有的结果一致，9 个认出是生成工具但报的是它沿用的写法，20 个没认出，另有 1 个参考工具没读到 |
| 既没有标识也没有凭证的 | 146 | 没有一个被误报；参考工具 aicheck 0.2.0 对其中 145 个也没有读到声明，剩下 1 个是坏文件，它自己退出了 |
| 官方工具签名、我们核对 | 68 | 68 个一致，其中 34 个各改了一个字节，两边都判对不上 |

宽高和时长跟 ExifTool 13.71 比过。认得出格式的文件里，宽高有 3 个 JPEG 没读到，其余一致；时长读到的 17 个都一致。

名单和时间戳那一行有重复的文件，没有去重，2 个官方工具拒绝读的没有算进去。

## 大视频只读多少

- 100 MB 的画面数据，标识写在末尾，没有内容凭证：只读 168 个字节就找到了标识。这个数由单元测试 `ReadAmountTest` 守着。
- ffmpeg 生成的 105 MB 视频，带声音和完整的索引：读了 309 个字节。1.2 GB 的同样是 309 个字节。
- 带内容凭证的要把整个文件过一遍，才知道内容改没改过。1.2 GB 的视频在 4 核的电脑上用了 3.6 秒，Java 的内存限制在 64 MB 也能跑完。手机上的用时没有量。

JPEG 是例外：图像数据没有写长度，要一路找到结尾，所以会把整张图读一遍。

## 样本从哪里来

| 样本集 | 仓库 | 提交 | 内容 |
|---|---|---|---|
| sd-metadata | enslo/sd-metadata | 974a58a | 各种生成工具、AI 产品导出的成品 |
| sd-parsers | d3x-at/sd-parsers | 0949676 | 生成工具的成品和坏文件 |
| prompt-reader | receyuki/stable-diffusion-prompt-reader | b762e55 | 界面截图和图标，用来看会不会误报 |
| c2pa-rs | contentauth/c2pa-rs | f7f8d68 | 官方实现的测试文件，含故意改坏的 |
| public-testfiles | c2pa-org/public-testfiles | 22beccc | 官方公开测试集 |
| aicheck | MatrixA/aicheck | 407b055 | 只取程序输出做对照，没有看它的源码 |

aicheck 的样本多数存在 Git LFS 里，下载受限，只对照了拿到实体的 24 个。所有样本都没有放进本仓库。

文件名里带着 AI 产品或模型名字的，下面只写内容的 SHA-256 前 12 位，可以在样本集里用它找到原文件。

重做一遍的办法：克隆上面的仓库并切到对应提交；对每个文件调用 `FileMarks.read`；带凭证的和 `c2patool -d 文件` 的结果比，查名单时加 `trust --trust_anchors`，指向官方名单；宽高、时长和字段用 `exiftool -a -G1` 看。

## 不一致的，逐条查过

内容凭证 5 个：

- `sig_es256.jpg`：官方工具报签名对不上，我们报对得上。签名在数学上成立，问题出在证书：只在 2001 年有效，缺了规范要求的几项。官方源码后来改了，注释写明证书不合格不等于签名对不上。
- `legacy.mp4`：签名同上，用的是一张电子邮件证书。它的文件内容用的是已经停用的旧算法，我们写「没有核对」。
- `no_alg.jpg`：没有写明用什么哈希算法。官方工具直接报错；我们写说明没有核对，签名和文件内容对不上。
- `prerelease.jpg`：规范定稿以前的写法。官方工具拒绝读，我们写说明对不上。
- `polyglot_signed.jpg`：图片后面接了一份 PDF。这一版官方工具报对得上，我们报后面多出了没有签名的内容。官方最新的测试也要求判为不通过。把 PDF 剪掉以后，两边都报对得上。

最后这个文件帮我们查出过一个错：JPEG 里的重启标记，官方工具的列法和规范原文不一样，我们原来只认一种，会把完好的文件说成改过。现在两种都认，也补了测试。

时间戳 35 个：都是旧写法，盖章的是 DigiCert 的通用服务或厂商自建的机构，不在 C2PA 的时间戳名单里。官方工具对旧写法不查名单；我们照写时间，但注明机构不在名单里，也不拿它证明证书当时有效。

没认出的 20 个生成工具成品：

- 12 个写的是自己网站的格式（Dezgo、KusArt、Hugging Face 上的演示页）。没有公开说明，我们没有收。
- 4 个是 MKV、WebM，这两种格式还不会读。
- 2 个把信息藏在像素里或者原本就没有元数据，读文件说明读不到：一个是隐写的 PNG，一个是转存时丢了记录的 MOV。
- 1 个旧版 InvokeAI 只有一个 `Dream` 字段，名字太普通，没有收；同时带着 `sd-metadata` 的那种认得出。
- 1 个 SD.Next 的文件没有写采样器。规则要求步数和采样器都写了才算，免得把普通文字当成记录。

## 哪些有真实文件证实

| 能力 | 真实文件 | 官方工具现场签的 | 只有自造文件 |
|---|---|---|---|
| 国家标准标识 | PNG 文字块 1 个、PNG 里的 EXIF 1 个，性质都是「属于」 | | JPEG、WebP、GIF、HEIF、AVI、WAV、MP3、FLAC、MP4；「可能」「疑似」；二次转成字符串等写法 |
| IPTC 来源类型 | JPEG、PNG、WebP、MP4 | | 其他格式 |
| 生成工具记录 | JPEG、PNG、WebP、MP4、MP3 | | Midjourney 的 `Job ID` 写法，照的是公开资料 |
| 拍摄记录 | JPEG、PNG、MOV | | 安卓录像的字段 |
| 内容凭证 | JPEG、PNG、MP3、MP4 | GIF、WebP、WAV、AVI、FLAC、HEIF、AVIF、M4A、MOV | |
| 签名算法 | ES256、ES384、PS256、Ed25519 | ES512、PS384、PS512 | |
| 按字节区间核对内容 | JPEG、PNG、MP3 | GIF、WebP、WAV、AVI、FLAC | |
| 按盒子核对内容 | MP4 | HEIF、AVIF、M4A、MOV，其中 HEIF、M4A、MOV、MP4 也测了切成小块的写法 | |
| 按段核对内容 | JPEG 1 个 | | PNG。GIF 照规范写了，没有样本，也没有测过 |
| 更新清单 | JPEG 1 个 | | |
| 拍摄凭证 | 没有名单里的相机签的样本 | | 用测试机构签的 JPEG |

「官方工具现场签的」是拿 c2pa-rs 仓库里的公开样本，用 c2patool 和它自带的测试证书签名，再由我们核对。

## 还不会读的

- MKV、WebM、OGG、TIFF、DNG、JPEG XL、SVG、PDF。会说认不出格式，不会说没有标识就是真的。
- 放在网上、文件里只有网址的凭证；压缩过的凭证；分成许多片段的流媒体。
- WAV、WebP、AVI 按段核对的写法，以及凭证里写明有几段不核对的写法，会写「没有核对」。
- 一个 JPEG 里连着放好几张图、又按段逐张列出的写法，现在会报文件结构变了。没有遇到真实样本。
- 证书有没有被吊销，那要联网。
- 藏在像素、声音里的水印。
- 段与段之间夹着多余字节的 JPEG，只读到出错的地方，卡片里会写有的地方读不通。上面 3 个没读到宽高的就是这种。
- MP3 的时长。

## 带内容凭证的文件

| 样本集 | 文件 | 格式 | 签名 | 凭证里的说明 | 文件内容 | 我们的结果 | 官方工具 |
|---|---|---|---|---|---|---|---|
| aicheck | `3752524b60b9` | MP3 | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| aicheck | `469f36e810ac` | JPEG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| aicheck | `e315abfec13a` | JPEG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| aicheck | `023b251f7d9e` | PNG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| aicheck | `844202ee5395` | PNG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| aicheck | `eb82f088e286` | PNG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| public-testfiles | adobe-20220124-C.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CACA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CACAICAICICA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CAI.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CAIAIIICAICIICAIICICA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CAICA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CAICAI.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CI.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CICA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CICACACA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CIE-sig-CA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-CII.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-E-dat-CA.jpg | JPEG | 对得上 | 对得上 | 对不上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-E-sig-CA.jpg | JPEG | 对不上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-E-uri-CA.jpg | JPEG | 对得上 | 对不上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-E-uri-CIE-sig-CA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-XCA.jpg | JPEG | 对得上 | 对得上 | 对不上 | 没有来源记载 | 一致 |
| public-testfiles | adobe-20220124-XCI.jpg | JPEG | 对得上 | 对得上 | 对不上 | 没有来源记载 | 一致 |
| public-testfiles | truepic-20230212-camera.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | truepic-20230212-landscape.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| public-testfiles | truepic-20230212-library.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | C.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | CA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | CACA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | CACAE-uri-CA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | CA_ct.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | CIE-sig-CA.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | C_with_CAWG_data.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | E-sig-CA.jpg | JPEG | 对不上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | XCA.jpg | JPEG | 对得上 | 对得上 | 对不上 | 没有来源记载 | 一致 |
| c2pa-rs | adobe-20220124-E-clm-CAICAI.jpg | JPEG | 对得上 | 对不上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | boxhash.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | sig_es256.jpg | JPEG | 对得上 | 对得上 | 对得上 | 写明 AI | 不一致，见下文 |
| c2pa-rs | dashinit.mp4 | MP4 | 对得上 | 对得上 | 对不上 | 没有来源记载 | 一致 |
| c2pa-rs | exp-test1.png | PNG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | legacy.mp4 | MP4 | 对得上 | 对得上 | 没有核对 | 没有来源记载 | 不一致，见下文 |
| c2pa-rs | legacy_ingredient_hash.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | no_alg.jpg | JPEG | 对不上 | 没有核对 | 对不上 | 没有来源记载 | 不一致，见下文 |
| c2pa-rs | ocsp.jpg | JPEG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| c2pa-rs | ocsp_with_assertion.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | polyglot_signed.jpg | JPEG | 对得上 | 对得上 | 对不上 | 没有来源记载 | 不一致，见下文 |
| c2pa-rs | prerelease.jpg | JPEG | 对得上 | 对不上 | 对得上 | 没有来源记载 | 不一致，见下文 |
| c2pa-rs | update_manifest.jpg | JPEG | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| c2pa-rs | video1.mp4 | MP4 | 对得上 | 对得上 | 对得上 | 没有来源记载 | 一致 |
| sd-metadata | `aabc79ff3582` | JPEG | 对得上 | 对得上 | 对得上 | 只有线索 | 一致 |
| sd-metadata | `a655596723d2` | JPEG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| sd-metadata | `04d692444216` | JPEG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| sd-metadata | `c0db80283897` | MP4 | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| sd-metadata | `9168e6191b71` | MP4 | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| sd-metadata | `300875b934c4` | PNG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| sd-metadata | `21e6e49d73ac` | PNG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| sd-metadata | `49541c01e508` | PNG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| sd-metadata | `5e3f14bdfcb8` | PNG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |
| sd-metadata | `1c08bdc0ad73` | PNG | 对得上 | 对得上 | 对得上 | 写明 AI | 一致 |

## 带标识或生成工具记录的文件

「应该是什么」一列，生成工具的成品按样本集自己的归类，其余看参考工具有没有读到。

| 样本集 | 文件 | 格式 | 读到的字段 | 我们的结果 | 应该是什么 | 一致 |
|---|---|---|---|---|---|---|
| aicheck | `14d89129ba44` | PNG | EXIF Make | 只有线索：Ideogram | 参考工具也读到了 | 是 |
| aicheck | `a9ec66aa58e1` | PNG | XMP Iptc4xmpExt:DigitalSourceType | 写明 AI | 参考工具也读到了 | 是 |
| aicheck | `daa2e47b87e3` | PNG | XMP Iptc4xmpExt:DigitalSourceType | 写明 AI | 参考工具也读到了 | 是 |
| aicheck | `96d60220d4a3` | PNG | XMP Iptc4xmpExt:DigitalSourceType | 写明 AI | 参考工具也读到了 | 是 |
| aicheck | `628c25619727` | PNG | XMP Iptc4xmpExt:DigitalSourceType | 写明 AI | 参考工具也读到了 | 是 |
| aicheck | `9047b4a374c7` | MP3 | ID3 COMM | 只有线索：Suno | 参考工具也读到了 | 是 |
| sd-metadata | civitai-hires.jpg | JPEG | EXIF UserComment、EXIF Software | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | civitai-lora-hires.jpg | JPEG | EXIF UserComment、EXIF Software | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | civitai-lora.jpg | JPEG | EXIF UserComment、EXIF Software | 只有线索：Stable Diffusion | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | civitai-upscale.jpg | JPEG | EXIF UserComment、EXIF Software | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | civitai.jpeg | JPEG | EXIF UserComment、EXIF Software | 只有线索：Stable Diffusion | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | comfyui-comfy-image-saver-with-workflow.jpeg | JPEG | EXIF Make、EXIF Model、EXIF UserComment | 只有线索：ComfyUI、Stable Diffusion | ComfyUI | 是 |
| sd-metadata | comfyui-comfy-image-saver.jpeg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | ComfyUI | 认出是生成工具，报的是它沿用的写法 |
| sd-metadata | comfyui-save-image-extended.jpeg | JPEG | EXIF ImageDescription、EXIF Make | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-save-image-lora-manager.jpg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | ComfyUI | 认出是生成工具，报的是它沿用的写法 |
| sd-metadata | comfyui-saveimage-plus.jpg | JPEG | EXIF UserComment | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-saveimagewithmetadata.jpeg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | ComfyUI | 认出是生成工具，报的是它沿用的写法 |
| sd-metadata | dezgo-long.jpg | JPEG | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | dezgo.jpg | JPEG | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | easy-diffusion.jpeg | JPEG | EXIF UserComment | 只有线索：Easy Diffusion | Easy Diffusion | 是 |
| sd-metadata | fooocus-a1111.jpg | JPEG | EXIF Software、EXIF UserComment | 只有线索：Fooocus、Stable Diffusion | Fooocus | 是 |
| sd-metadata | fooocus.jpg | JPEG | EXIF Software | 只有线索：Fooocus | Fooocus | 是 |
| sd-metadata | forge-classic-hires.jpeg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-classic.jpeg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-neo.jpeg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | reforge-hires.jpeg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | reforge.jpeg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | sd-next-hires.jpg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | sd-next.jpg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | sd-webui.jpg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | swarmui.jpg | JPEG | EXIF UserComment | 只有线索：SwarmUI | SwarmUI | 是 |
| sd-metadata | `eb0ed1b446dc` | 不认识 | 无 | 没有来源记载 | ComfyUI | 否 |
| sd-metadata | `f166fd3a673a` | 不认识 | 无 | 没有来源记载 | Stable Diffusion | 否 |
| sd-metadata | `2fab7efd9f32` | MOV | QuickTime 说明 ©swr | 没有来源记载 | ComfyUI | 否 |
| sd-metadata | `d8a21e83e25f` | MP4 | MP4 元数据 encoder | 没有来源记载 | 样本集注明没有元数据 | 是 |
| sd-metadata | `05ed4ef7fc9a` | MP4 | MP4 元数据 workflow、MP4 元数据 prompt、MP4 元数据 encoder | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | `035bcb9e549d` | MP4 | MP4 元数据 workflow、MP4 元数据 prompt、MP4 元数据 encoder | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | `84f8097ff913` | MP4 | MP4 元数据 desc、MP4 元数据 ©too | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | civitai-lora-hires.png | PNG | EXIF UserComment、EXIF Software | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | civitai-lora.png | PNG | EXIF UserComment、EXIF Software | 只有线索：Stable Diffusion | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | `8c202149b57e` | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-comfy-image-saver.png | PNG | PNG tEXt parameters、PNG tEXt prompt、PNG tEXt workflow | 只有线索：Stable Diffusion、ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-comfyroll-lora.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-comfyroll.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-easy-lora-stack.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-easy-lora-switcher.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-efficiency-lora.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-group-nodes.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-hires.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-lora-manager.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-lora-model-only.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-lora.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-low-denoise.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-rgthree-lora-loader-stack.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-rgthree-lora-tag.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-rgthree-power-lora-loader.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-rgthree.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-save-image-extended.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-save-image-lora-manager-lora-tags.png | PNG | PNG tEXt parameters、PNG tEXt workflow | 只有线索：Stable Diffusion、ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-save-image-lora-manager-without-workflow.png | PNG | PNG tEXt parameters | 只有线索：Stable Diffusion | ComfyUI | 认出是生成工具，报的是它沿用的写法 |
| sd-metadata | comfyui-save-image-lora-manager.png | PNG | PNG tEXt parameters、PNG tEXt workflow | 只有线索：Stable Diffusion、ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-saveimage-plus.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-saveimagewithmetadata.png | PNG | PNG tEXt parameters、PNG tEXt prompt、PNG tEXt workflow | 只有线索：Stable Diffusion、ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-stealth-alpha-comp.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-stealth-alpha-raw.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-stealth-rgb-comp.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-stealth-rgb-raw.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-upscale.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | dezgo-lora.png | PNG | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | dezgo.png | PNG | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | draw-things-lora.png | PNG | XMP dc:description、XMP xmp:CreatorTool | 只有线索：Stable Diffusion、Draw Things | Draw Things | 是 |
| sd-metadata | easy-diffusion-hires.png | PNG | PNG tEXt use_stable_diffusion_model | 只有线索：Easy Diffusion | Easy Diffusion | 是 |
| sd-metadata | easy-diffusion-lora.png | PNG | PNG tEXt use_stable_diffusion_model | 只有线索：Easy Diffusion | Easy Diffusion | 是 |
| sd-metadata | easy-diffusion-single-lora.png | PNG | PNG tEXt use_stable_diffusion_model | 只有线索：Easy Diffusion | Easy Diffusion | 是 |
| sd-metadata | easy-diffusion.png | PNG | PNG tEXt use_stable_diffusion_model | 只有线索：Easy Diffusion | Easy Diffusion | 是 |
| sd-metadata | easy-reforge.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | fooocus-a1111.png | PNG | PNG iTXt parameters、PNG tEXt fooocus_scheme | 只有线索：Stable Diffusion、Fooocus | Fooocus | 是 |
| sd-metadata | fooocus.png | PNG | PNG tEXt fooocus_scheme | 只有线索：Fooocus | Fooocus | 是 |
| sd-metadata | forge-classic-adetailer.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-classic-en.png | PNG | PNG tEXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-classic-hires.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-classic-lora.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-classic-lora_with_comma.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-classic.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-neo-adetailer.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-neo-hires.png | PNG | PNG tEXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-neo.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-stealth-alpha-comp.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-stealth-alpha-raw.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-stealth-rgb-comp.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-stealth-rgb-raw.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | huggingface-space-upscale.png | PNG | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | huggingface-space.png | PNG | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | invokeai-en.png | PNG | PNG tEXt invokeai_metadata、PNG tEXt invokeai_graph | 只有线索：InvokeAI | InvokeAI | 是 |
| sd-metadata | invokeai-hires.png | PNG | PNG iTXt invokeai_metadata、PNG iTXt invokeai_graph | 只有线索：InvokeAI | InvokeAI | 是 |
| sd-metadata | invokeai-lora.png | PNG | PNG iTXt invokeai_metadata、PNG iTXt invokeai_graph | 只有线索：InvokeAI | InvokeAI | 是 |
| sd-metadata | invokeai.png | PNG | PNG iTXt invokeai_metadata、PNG iTXt invokeai_graph | 只有线索：InvokeAI | InvokeAI | 是 |
| sd-metadata | `dc3477104fa9` | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | `de084e1c5996` | PNG | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | kusart-easy-3styles.png | PNG | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | `cef74349dd8a` | PNG | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | kusart-xl.png | PNG | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | novelai-curated.png | PNG | PNG tEXt Title、PNG tEXt Software、PNG tEXt Source | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | novelai-full-3char.png | PNG | PNG tEXt Title、PNG tEXt Software、PNG tEXt Source | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | novelai-full.png | PNG | PNG tEXt Title、PNG tEXt Software、PNG tEXt Source | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | novelai-ref.png | PNG | PNG tEXt Title、PNG tEXt Software、PNG tEXt Source | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | novelai-v3-i2i-empty.png | PNG | PNG tEXt Software、PNG tEXt Source | 只有线索：NovelAI、Stable Diffusion | NovelAI | 是 |
| sd-metadata | novelai-v3.png | PNG | PNG tEXt Software、PNG tEXt Source | 只有线索：NovelAI、Stable Diffusion | NovelAI | 是 |
| sd-metadata | novelai-v5-full-i2i.png | PNG | PNG tEXt Title、PNG tEXt Software、PNG tEXt Source | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | novelai-v5-full.png | PNG | PNG tEXt Title、PNG tEXt Software、PNG tEXt Source | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | reforge-hires.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | reforge.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | ruined-fooocus-lora.png | PNG | PNG tEXt parameters | 只有线索：Fooocus | Fooocus | 是 |
| sd-metadata | ruined-fooocus.png | PNG | PNG tEXt parameters | 只有线索：Fooocus | Fooocus | 是 |
| sd-metadata | sd-next-en.png | PNG | 无 | 没有来源记载 | Stable Diffusion | 否 |
| sd-metadata | sd-next-hires.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | sd-next-lora.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | sd-next.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | sd-webui-hires.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | sd-webui.png | PNG | PNG iTXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | stability-matrix-hires.png | PNG | PNG tEXt prompt、PNG tEXt parameters | 只有线索：ComfyUI、Stable Diffusion | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | stability-matrix-lora.png | PNG | PNG tEXt prompt、PNG iTXt parameters | 只有线索：ComfyUI、Stable Diffusion | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | stability-matrix-upscale.png | PNG | PNG tEXt prompt、PNG tEXt parameters | 只有线索：ComfyUI、Stable Diffusion | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | stability-matrix.png | PNG | PNG tEXt prompt、PNG tEXt parameters | 只有线索：ComfyUI、Stable Diffusion | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | swarmui-hires.png | PNG | PNG tEXt prompt、PNG tEXt parameters | 只有线索：ComfyUI、SwarmUI | SwarmUI | 是 |
| sd-metadata | swarmui-lora.png | PNG | PNG tEXt parameters | 只有线索：SwarmUI | SwarmUI | 是 |
| sd-metadata | swarmui-upscale.png | PNG | PNG tEXt prompt、PNG tEXt parameters | 只有线索：ComfyUI、SwarmUI | SwarmUI | 是 |
| sd-metadata | swarmui.png | PNG | PNG tEXt prompt、PNG tEXt parameters | 只有线索：ComfyUI、SwarmUI | SwarmUI | 是 |
| sd-metadata | tensorart-lora.png | PNG | PNG tEXt prompt | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | tensorart.png | PNG | PNG tEXt prompt | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-metadata | `d075cefc37bd` | 不认识 | 无 | 没有来源记载 | ComfyUI | 否 |
| sd-metadata | `2130ce85fe91` | 不认识 | 无 | 没有来源记载 | ComfyUI | 否 |
| sd-metadata | `36ff91da02cb` | WEBP | EXIF Make、EXIF Model | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-comfy-image-saver.webp | WEBP | EXIF UserComment | 只有线索：Stable Diffusion | ComfyUI | 认出是生成工具，报的是它沿用的写法 |
| sd-metadata | comfyui-save-image-extended.webp | WEBP | EXIF ImageDescription、EXIF Make | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-save-image-kj.webp | WEBP | EXIF Make、EXIF Model | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-save-image-lora-manager.webp | WEBP | EXIF ImageDescription、EXIF UserComment | 只有线索：ComfyUI、Stable Diffusion | ComfyUI | 是 |
| sd-metadata | comfyui-saveimage-plus.webp | WEBP | EXIF UserComment | 只有线索：ComfyUI | ComfyUI | 是 |
| sd-metadata | comfyui-saveimagewithmetadata-lora.webp | WEBP | EXIF UserComment | 只有线索：Stable Diffusion | ComfyUI | 认出是生成工具，报的是它沿用的写法 |
| sd-metadata | comfyui-saveimagewithmetadata.webp | WEBP | EXIF UserComment | 只有线索：Stable Diffusion | ComfyUI | 认出是生成工具，报的是它沿用的写法 |
| sd-metadata | dezgo-long.webp | WEBP | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | dezgo.webp | WEBP | 无 | 没有来源记载 | 生成工具（样本集按网站归类） | 否 |
| sd-metadata | easy-diffusion-lora.webp | WEBP | EXIF UserComment | 只有线索：Easy Diffusion | Easy Diffusion | 是 |
| sd-metadata | easy-diffusion-single-lora.webp | WEBP | EXIF UserComment | 只有线索：Easy Diffusion | Easy Diffusion | 是 |
| sd-metadata | fooocus.webp | WEBP | EXIF Software | 只有线索：Fooocus | Fooocus | 是 |
| sd-metadata | forge-classic-hires.webp | WEBP | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-classic.webp | WEBP | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | forge-neo.webp | WEBP | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | novelai-curated.webp | WEBP | EXIF Software、EXIF DocumentName | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | novelai-full-3char.webp | WEBP | EXIF DocumentName、EXIF Software | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | novelai-i2i-empty.webp | WEBP | EXIF DocumentName、EXIF Software | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | novelai-v3-i2i-empty.webp | WEBP | EXIF Software | 只有线索：Stable Diffusion | NovelAI | 认出是生成工具，报的是它沿用的写法 |
| sd-metadata | novelai-v3.webp | WEBP | EXIF Software | 只有线索：Stable Diffusion | NovelAI | 认出是生成工具，报的是它沿用的写法 |
| sd-metadata | novelai-v5-full-i2i-empty.webp | WEBP | EXIF DocumentName、EXIF Software | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | novelai-v5-full.webp | WEBP | EXIF DocumentName、EXIF Software | 只有线索：NovelAI | NovelAI | 是 |
| sd-metadata | reforge-hires.webp | WEBP | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | sd-next-hires.webp | WEBP | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | sd-next.webp | WEBP | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | sd-webui.webp | WEBP | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-metadata | swarmui.webp | WEBP | EXIF UserComment | 只有线索：SwarmUI | SwarmUI | 是 |
| sd-parsers | text_after_idat.png | PNG | PNG zTXt parameters | 只有线索：Stable Diffusion | 生成工具（样本集按网站归类） | 是 |
| sd-parsers | automatic1111_cropped.jpg | JPEG | EXIF UserComment | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-parsers | automatic1111_cropped.png | PNG | PNG tEXt parameters | 只有线索：Stable Diffusion | Stable Diffusion | 是 |
| sd-parsers | automatic1111_stealth.png | PNG | 无 | 没有来源记载 | Stable Diffusion | 否 |
| sd-parsers | img2img_cropped.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-parsers | night_evening_day_morning_cropped.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-parsers | noisy_latents_3_subjects_cropped.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-parsers | unclip_2pass_cropped.png | PNG | PNG tEXt prompt、PNG tEXt workflow | 只有线索：ComfyUI | 生成工具（样本集按网站归类） | 是 |
| sd-parsers | fooocus1_cropped.png | PNG | PNG tEXt fooocus_scheme | 只有线索：Fooocus | Fooocus | 是 |
| sd-parsers | invokeai_dream1.png | PNG | 无 | 没有来源记载 | InvokeAI | 否 |
| sd-parsers | invokeai_imeta1.png | PNG | PNG tEXt invokeai_metadata | 只有线索：InvokeAI | InvokeAI | 是 |
| sd-parsers | invokeai_sdmeta1.png | PNG | PNG tEXt sd-metadata | 只有线索：InvokeAI | InvokeAI | 是 |
| sd-parsers | novelai1_cropped.png | PNG | PNG tEXt Software、PNG tEXt Source | 只有线索：NovelAI、Stable Diffusion | NovelAI | 是 |
| sd-metadata | `de4eff8696e6` | JPEG | XMP Iptc4xmpExt:DigitalSourceType | 写明 AI | 参考工具也读到了 | 是 |
| sd-metadata | `52c813926d57` | MP4 | XMP Iptc4xmpExt:DigitalSourceType、MP4 元数据 ©too | 写明 AI | 参考工具没有读到 | 参考工具漏了 |
| sd-metadata | `c461949972f3` | PNG | 国标标识（EXIF） | 写明 AI | 参考工具也读到了 | 是 |
| sd-metadata | `e21d5253fd9e` | WEBP | XMP Iptc4xmpExt:DigitalSourceType | 写明 AI | 参考工具也读到了 | 是 |

## 没有标识也没有凭证的文件

我们都报「没有找到」，没有一个说成是真的。

| 样本集 | 格式 | 个数 | 文件 |
|---|---|---|---|
| aicheck | JPEG | 5 | `bb0b4b91804a`、`9b19fec85e50`、`8a6679a10179`、`040099ecee8b`、`c8835a052949` |
| aicheck | MP3 | 5 | `0df240c2665e`、`25280a023eec`、`1cc0cd4f0658`、`ecb47ea83d72`、`16993d35690c` |
| aicheck | PNG | 1 | `6e0309cf7e56` |
| c2pa-rs | AVI | 1 | test.avi |
| c2pa-rs | AVIF | 1 | sample1.avif |
| c2pa-rs | FLAC | 1 | sample1.flac |
| c2pa-rs | GIF | 1 | sample1.gif |
| c2pa-rs | HEIF | 2 | sample1.heic、sample1.heif |
| c2pa-rs | JPEG | 6 | IMG_0003.jpg、P1000827.jpg、cloud.jpg、cloudx.jpg、earth_apollo17.jpg、no_manifest.jpg |
| c2pa-rs | M4A | 1 | sample1.m4a |
| c2pa-rs | MOV | 1 | c.mov |
| c2pa-rs | MP3 | 2 | id3v23_compression_underflow.mp3、sample1.mp3 |
| c2pa-rs | MP4 | 6 | BigBuckBunny_320x180.mp4、BigBuckBunny_2s_init.mp4、BigBuckBunny_2s_init.mp4、BigBuckBunny_2s_init.mp4、nested_moov_1000.mp4、video1_no_manifest.mp4 |
| c2pa-rs | PNG | 3 | libpng-test.png、libpng-test_with_url.png、sample1.png |
| c2pa-rs | WAV | 3 | riff_bomb_1000.wav、sample1.wav、sample3.invalid.wav |
| c2pa-rs | WEBP | 5 | mars.webp、sample1.webp、test.webp、test_lossless.webp、test_xmp.webp |
| c2pa-rs | 不认识 | 1 | dash1.m4s |
| prompt-reader | PNG | 12 | comfyui_sdxl.png、export.png、remove.png、save.png、screenshot_v100.png、screenshot_v101.png、screenshot_v110.png、screenshot_v120.png、screenshot_v130.png、screenshot_v132.png、screenshot_v134.png、single_line_prompt.png |
| prompt-reader | 界面图标 | 60 | 按钮图标，用来看会不会误报 |
| public-testfiles | JPEG | 18 | contentauth-urn-uuid-4d971750-1db4-4492-a87c-5c3e7ed33efc.jpg、contentauth-urn-uuid-04cdf4ec-f713-4e47-a8d6-7af56501ce4b.jpg、xmp.iid-813ee422-9736-4cdc-9be6-4e35ed8e41cb.jpg、contentauth-urn-uuid-cce91617-35dd-44e9-8ea8-f85380524443.jpg、contentauth-urn-uuid-1a2e69c6-a405-4ed7-a33f-d9183ffda710.jpg、contentauth-urn-uuid-8f599860-7021-40af-a751-369f6a8bb66e.jpg、contentauth-urn-uuid-a7afe477-69de-403b-912c-ba62c1f6bf23.jpg、contentauth-urn-uuid-8bb8ad50-ef2f-4f75-b709-a0e302d58019.jpg、xmp.iid-8a00de7a-e694-43b2-a7e6-ed950421a21a.jpg、contentauth-urn-uuid-05d8710f-0f8e-4fc0-9c9f-065a84099cc7.jpg、contentauth-urn-uuid-f37fff21-e50f-4777-9978-835f9fa18bac.jpg、contentauth-urn-uuid-a4ec0a2e-2a4a-4652-bede-762c0362b236.jpg、contentauth-urn-uuid-80439641-e34b-4b24-81b5-8a8f462cb30d.jpg、contentauth-urn-uuid-1c8e975a-0881-46f0-b07e-58f1b3a34a74.jpg、urn-uuid-cfcf3edf-245e-4ba9-80d8-07b4ed4dffaf.jpg、com.truepic-urn-uuid-37742c5e-8a27-49fa-8302-3f079fcb76b9.jpg、com.truepic-urn-uuid-03cf7b6b-11bc-4b2e-b760-b515a4e1141c.jpg、com.truepic-urn-uuid-3e3ecbb7-0fa8-44dc-a2ad-f211bbc0012b.jpg |
| sd-metadata | JPEG | 2 | empty.jpg、gimp.jpg |
| sd-metadata | PNG | 3 | empty.png、gimp-en.png、gimp.png |
| sd-metadata | WEBP | 2 | empty.webp、gimp.webp |
| sd-parsers | JPEG | 1 | empty_image.jpg |
| sd-parsers | PNG | 2 | example_output.png、empty_image.png |
| sd-parsers | 不认识 | 1 | empty_file.png |
