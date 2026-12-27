# PDFSpilit 应用包

已经位于本目录时，使用 Python 3.11–3.13 的外部虚拟环境执行以下命令。

```bash
python -m pip install -r requirements.txt
python app.py
```

默认访问 [本地首页](http://127.0.0.1:5000/)。在仓库根目录也可执行 `python pdfSplit/app.py`。运行时使用 Flask 3.1、Werkzeug 3.1.9 以上的 3.x 和 pypdf 7.4.2 以上的 7.x。在仓库根目录执行 `python -m pip install .` 后，可直接运行 `pdfsplit` 启动开发服务器。生产部署使用 `pdfSplit.wsgi:app` 或 `pdfSplit:create_app`，关闭调试模式。安装、环境变量、拆分限制、清理时机和离线检查命令见 [根目录说明](../README.md)。

## 生产配置示例

以下命令假设已在仓库根目录执行 `python -m pip install ".[serve]"`，前端代理提供 HTTPS，服务账户独占可写目录。用 `python -c 'import secrets; print(secrets.token_urlsafe(32))'` 一次性生成密钥，安全保存并在所有 worker 挂载相同的密钥文件。

```bash
PDFSPLIT_SECRET_KEY="$(cat /run/secrets/pdfsplit_key)" || exit 1
export PDFSPLIT_SECRET_KEY="${PDFSPLIT_SECRET_KEY:?请配置持久随机密钥}"
export PDFSPLIT_STORAGE_ROOT=/var/lib/pdfspilit
export PDFSPLIT_SESSION_COOKIE_SECURE=1
export PDFSPLIT_DEBUG=0
waitress-serve --listen=127.0.0.1:8000 --call pdfSplit:create_app
```

空密钥和纯空白密钥会触发进程随机密钥回退，进程重启或切换 worker 时会话及 CSRF 校验可能失效。请使用至少 32 字节的随机数据生成密钥。可写源码树的默认存储为 `pdfSplit/instance/`，普通安装或只读源码树使用 `~/.pdfspilit/instance/`。

## 模块职责

| 文件 | 职责 |
| --- | --- |
| `__init__.py`、`config.py` | 应用工厂、环境配置和清理钩子 |
| `app.py`、`wsgi.py` | 开发命令行和生产 WSGI 入口 |
| `security.py`、`routes.py` | 会话、CSRF、安全头、页面和错误响应 |
| `storage.py` | UUID 目录、归属检查、原子领取、过期回收 |
| `ranges.py` | 校验页码、间隔与输出配额，生成从零开始的页索引组 |
| `names.py`、`pdf_service.py` | Unicode 名称清洗、PDF 解析、限量写入 ZIP |
| `templates/`、`static/` | Jinja 模板和本地 CSS、JS、图标 |

## 工厂配置

在仓库根目录或安装包后可以导入工厂。传入的配置覆盖环境变量和默认值。导入包或构造应用均不会创建上传目录。

```python
from pdfSplit import create_app

app = create_app(
    {
        "MAX_FORM_PARTS": 12,
        "MAX_PAGES": 300,
        "MAX_RANGES": 50,
        "MAX_OUTPUT_FILES": 100,
        "MAX_TOTAL_OUTPUT_PAGES": 300,
    }
)
```

`MAX_CONTENT_LENGTH`、`MAX_OUTPUT_PDF_BYTES`、`MAX_OUTPUT_ZIP_BYTES` 的单位为字节。每个 multipart 请求最多允许 `MAX_FORM_PARTS` 个部分（默认 12，含文件和普通字段），超限返回 413。

`STORAGE_ROOT`、`UPLOAD_TTL_SECONDS`（默认 1800 秒）和 `COLLECT_INTERVAL_SECONDS`（默认 20 秒，设为 0 可关闭节流）在创建应用时确定。到期立即禁止访问，后续动态请求按间隔回收过期目录和溢出临时文件。`uploads/` 与 `outputs/` 位于存储根目录内，均由应用按需创建。应用拒绝将存储根目录设为包目录、其祖先目录或静态资源和模板目录下的任何位置。请勿通过其他服务公开存储目录。
