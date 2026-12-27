# PDFSpilit

自托管的中文 PDF 拆分工具。选择或拖入一份 PDF，按页、按范围或按固定页数拆分，再下载一份 ZIP。浏览器只访问本服务，页面样式和脚本均随应用提供。文件由运行 Flask 的服务器处理。

## 本地运行

使用 Python 3.11–3.13。以下命令适用于 POSIX Shell，在仓库根目录执行。虚拟环境放在仓库之外。

```bash
python -m venv "$HOME/.venvs/pdfspilit"
source "$HOME/.venvs/pdfspilit/bin/activate"
python -m pip install -r pdfSplit/requirements.txt
python pdfSplit/app.py
```

打开 [本地首页](http://127.0.0.1:5000/)。也可以从根目录执行 `cd pdfSplit && python app.py`。在根目录执行 `python -m pip install .` 后，也可在任意目录运行 `pdfsplit` 启动开发服务器。首次安装依赖需要可用的软件源或本地包，之后运行和测试均可离线完成。

## 拆分规则

| 模式 | 输入示例 | 结果 |
| --- | --- | --- |
| 逐页拆分 | 5 页文档 | 5 份单页 PDF |
| 自定义范围 | `1-3, 5, 2-4` | 按输入顺序生成 3 份 PDF，共 7 页 |
| 固定间隔 | 5 页文档，间隔 `2` | 依次生成 2 页、2 页、1 页的 PDF |

- 上传请求上限为 50 MiB，包含表单开销。文件名须以 `.pdf` 结尾，忽略大小写。服务在首尾各 1024 字节内分别检查 `%PDF-` 和 `%%EOF`。pypdf 以兼容模式读取，允许前置注释、BOM、尾部填充和可恢复的格式偏差。拒绝无法解析、加密（含空密码）、页树无效、页数不一致或超出 1–2000 页的文件。
- 页码使用从 1 开始的十进制正整数，不带前导零。范围内可有空格，段间用英文逗号。最多 200 段、4096 个字符，允许重复或重叠，每次出现都会计数。间隔不能超过文档页数。
- 一次最多输出 500 份 PDF、累计 2000 页。压缩前 PDF 总量上限为 512 MiB，ZIP 上限为 256 MiB。逐页拆分超过 500 页时，请改用固定间隔或自定义范围。
- 例如上传 `报告.pdf` 后，下载名为 `报告_split.zip`，内含 `报告_001.pdf` 等文件。显示名保留中文和其他 Unicode 字符，清理路径、控制字符、保留名和连续点，限制主文件名长度。

## 存储与会话

每次上传生成独立 UUIDv4。源文件和元数据保存在 `uploads/<file_id>/` 下，只有原浏览器会话可操作。请启用 Cookie。表单参数错误可在有效期内重试。

拆分开始时，服务将目录原子移动到 `outputs/<file_id>/`，只有一个请求能领取成功。处理结束或中途失败都会尝试清理该目录。ZIP 在内存暂存至 8 MiB，超过阈值后转入临时文件，响应关闭时释放。启用 JavaScript 时，浏览器收齐 ZIP 后触发保存，停留在完成页可再次下载同一份结果。按 Esc 可中止等待。如果服务器已领取文件，取消请求后或需要重新拆分时须重新上传。禁用 JavaScript 时仍可原生提交表单。

未处理上传默认 30 分钟过期。过期后立即拒绝访问。后续匹配到应用路由的动态请求触发清理，每个应用实例默认至少间隔 20 秒扫描一次。清理范围包括过期上传、异常退出遗留的工作目录及输出区中符合命名规则的过期 ZIP 临时文件。没有后台定时器，服务空闲时文件可能继续占用磁盘。存储根目录须由应用账户独占，上传区和工作区须在同一文件系统上。

## 环境变量

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `PDFSPLIT_HOST` | `127.0.0.1` | 开发服务器监听地址 |
| `PDFSPLIT_PORT` | `5000` | 开发服务器端口 |
| `PDFSPLIT_DEBUG` | 关闭 | 仅限本地开发 |
| `PDFSPLIT_SECRET_KEY` | 进程随机 32 字节 | 去掉首尾空白，空值回退到进程密钥，重启或切换 worker 时会话可能失效 |
| `PDFSPLIT_SESSION_COOKIE_SECURE` | 关闭 | HTTPS 部署时设为 `1` |
| `PDFSPLIT_STORAGE_ROOT` | 可写源码树用 `pdfSplit/instance/`，安装包或只读源码用 `~/.pdfspilit/instance/` | 建议填写私有可写的绝对路径，相对路径从应用包目录解析。禁止指向包目录本身、其父目录、静态资源或模板目录及其子目录 |
| `PDFSPLIT_UPLOAD_TTL_SECONDS` | `1800` | 过期秒数，须为正整数 |
| `PDFSPLIT_COLLECT_INTERVAL_SECONDS` | `20` | 扫描最小间隔，非负整数秒，设为 0 关闭节流 |

布尔开关接受 `1`、`true`、`yes`、`on`，忽略大小写。首次保存有效上传时才创建目录。工厂配置 `MAX_FORM_PARTS` 默认允许 multipart 请求最多 12 个部分（包括文件和 CSRF 字段），超限返回 413。更多限制可通过 [工厂配置](pdfSplit/README.md) 调整。

## 生产部署

禁止在生产环境使用 Flask 开发服务器或调试器。安装生产依赖后，按平台选择一个 WSGI 入口。以下示例假定前端反向代理提供 HTTPS，部署系统将持久密钥挂载到 `/run/secrets/pdfsplit_key`，且服务账户独占可写的 `/var/lib/pdfspilit`。请按实际路径调整。

```bash
python -m pip install ".[serve]"
PDFSPLIT_SECRET_KEY="$(cat /run/secrets/pdfsplit_key)" || exit 1
export PDFSPLIT_SECRET_KEY="${PDFSPLIT_SECRET_KEY:?请配置持久随机密钥}"
export PDFSPLIT_STORAGE_ROOT=/var/lib/pdfspilit
export PDFSPLIT_SESSION_COOKIE_SECURE=1
export PDFSPLIT_DEBUG=0
# Gunicorn，适用于 Unix
gunicorn --bind 127.0.0.1:8000 --workers 2 pdfSplit.wsgi:app
# 或使用 Waitress
waitress-serve --listen=127.0.0.1:8000 --call pdfSplit:create_app
```

可用 `python -c 'import secrets; print(secrets.token_urlsafe(32))'` 一次性生成密钥并安全保存。密钥应由至少 32 字节的随机数据生成。应用会警告短密钥或明显单一的密钥。所有工作进程须共享同一密钥和存储，否则会话归属及 CSRF 校验可能失败。应用提供会话隔离、非安全 HTTP 方法的 CSRF 校验、严格 CSP 和动态响应禁缓存。对外开放前请阅读 [安全部署与披露说明](SECURITY.md)。

## 开发和离线检查

在根目录使用已激活的外部虚拟环境。首次执行 `python -m pip install -e ".[dev]"` 安装 Flask 3.1、Werkzeug 3.1.9 以上的 3.x、pypdf 7.4.2 以上的 7.x 及开发依赖。已装好依赖时可直接执行下列检查。

```bash
export PYTHONDONTWRITEBYTECODE=1
cache_dir="$(mktemp -d)"
export MYPY_CACHE_DIR="$cache_dir/mypy" RUFF_CACHE_DIR="$cache_dir/ruff"
export COVERAGE_FILE="$cache_dir/.coverage"
ruff check
ruff format --check
mypy
pytest -W error --cov=pdfSplit --cov-branch --cov-report=term-missing
python -m coverage json -o - | python tools/check_coverage.py
```

测试用 pypdf 动态生成样本，通过 Flask 测试客户端验证上传至下载全流程，无需浏览器、网络或外部 PDF 程序。GitHub Actions 在 Ubuntu 和 Windows 的 Python 3.11、3.12、3.13 上运行同一组检查，行覆盖率和分支覆盖率分别须达到 98%。Dependabot 每周检查 Python 依赖及 Actions 更新。

CI 还单独运行在线依赖审计，并在 Ubuntu 上用 Chrome 测试上传、拖放、错误恢复和 ZIP 下载。手动复现时需联网安装检查工具，浏览器用例依赖 Node.js 和 Google Chrome。以下命令沿用上面的临时目录。

```bash
python -m pip install pip-audit
pip-audit --strict -r pdfSplit/requirements.txt
npm install --prefix "$cache_dir/browser" --ignore-scripts playwright-core@1.59.1
NODE_PATH="$cache_dir/browser/node_modules" python -m tests.browser
```

[模块说明](pdfSplit/README.md) · [MIT 许可证](LICENSE)
