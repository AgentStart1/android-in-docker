# Android in Docker

容器化桌面与 Java 开发环境，提供 Appium 以实现 Android 自动化。每个镜像都包含 noVNC、VNC、JDK、Node.js、Python、Appium、SSH、Git 和 VS Code。

Android SDK 安装、AVD 创建和模拟器启动由固定版本的 `android-profile` 子模块提供。不包含 Android Studio 安装和 Docker-in-Docker。

## 环境要求

- Docker Engine 和 Docker Compose 2.24 或更新版本。
- 构建宿主上具备支持子模块的 Git、Python 3.10+ 和 Bash。
- 多平台发布需要 Docker Buildx 和镜像仓库访问权限。
- 能访问互联网以下载构建依赖。

构建脚本启动容器时映射 `/dev/kvm`，不需要特权模式。

## 快速开始

在仓库根目录初始化固定版本的 `desktop-in-docker` 和 `android-profile` 子模块：

```sh
git submodule update --init --recursive
```

交互创建或更新 `.env`：

```sh
python3 scripts/build-image.py -c
```

在 `.env` 中将 `DOCKER_USERNAME` 设置为镜像命名空间，构建和 Compose 启动都会使用它。命名空间为空时，构建并启动本地镜像。构建成功后，将完整 `IMAGE_REF` 保存到 `.env`，Compose 使用该精确引用。直接使用 Compose 时，必须设置 `IMAGE_REF`。

构建并启动环境：

```sh
mkdir -p data logs
touch data/authorized_keys
chmod 600 data/authorized_keys
python3 scripts/build-image.py -b -S
```

连接前，将 SSH 公钥添加到 `data/authorized_keys`。密码认证已禁用。

使用新版 Compose 前请重新构建桌面及 Android 镜像。`-S` 会创建缺失的 `logs` 目录和空的 `data/authorized_keys` 文件，保留已有文件的权限和内容。直接运行 Compose 时须提前创建这两个路径。容器用户需要能写入日志目录，SSH 授权文件以只读方式挂载。

独立的 `volume-init` 服务只挂载历史记录、Firefox、VS Code、SDK 和 AVD 的七个命名卷。首次启动或用户 UID/GID 变化时会递归迁移这些卷的所有权，大型 SDK 和 AVD 可能需要较长时间。迁移成功后，后续启动仅检查卷根目录和空标记目录 `.desktop-owner-v1` 的属主。若需重新迁移，先停止使用该卷的容器，再删除对应的空标记目录。请勿将这些卷配置为指向宿主机目录的绑定卷。

Docker 自动分配宿主端口，脚本启动后打印连接地址。可用服务如下：

| 服务 | 容器端口 | 连接方式 |
| --- | --- | --- |
| noVNC | 6080 | `http://localhost:<port>/vnc.html` |
| VNC | 5901 | `localhost:<port>` |
| Appium / Inspector | 4723 | 手动启动后访问 `http://localhost:<port>/inspector` |
| 模拟器 ADB | 5555 | 可用性取决于模拟器 profile 和网络绑定 |
| SSH | 22 | `ssh -p <port> debian@localhost` |

Appium 4 由用户手动启动。以下命令同时加载 Storage 和 Inspector，并启用跨域访问。请仅在可信网络开放映射端口。

```sh
~/bin/start-appium.sh
```

SSH 用户名取决于基础系统：Debian 为 `debian`，Ubuntu 为 `ubuntu`，Fedora 为 `user`。

不构建而直接启动已有镜像，或停止环境：

```sh
python3 scripts/build-image.py -S
python3 scripts/build-image.py -T
```

## 构建镜像

构建顺序为：

```text
desktop base layer → desktop image → Android development image
```

桌面依赖来自 `external/desktop-in-docker`，固定到本仓库记录的提交。其构建接收选定的系统、版本、桌面、时区和镜像源设置，在临时副本中运行，不读取子模块的 `.env`，也不修改其检出目录。

Android 镜像引用同一次构建先前生成的精确时间戳桌面标签。依赖构建失败会停止整个链路。

```sh
# Build the image
python3 scripts/build-image.py -b

# China mirror variant
python3 scripts/build-image.py -b --cn-mirror

# Eclipse Temurin instead of OpenJDK
python3 scripts/build-image.py -b --jdk-provider temurin

# Select a base system and version
python3 scripts/build-image.py -b -s ubuntu -v noble
python3 scripts/build-image.py -b -s fedora -v 43
# Fedora 44 requires Temurin for JDK 21, or a system OpenJDK 25 selection:
python3 scripts/build-image.py -b -s fedora -v 44 --jdk-provider temurin --no-cn-mirror
```

默认使用 Debian `trixie`、Xfce 和 OpenJDK 21。Android 镜像仅支持 Debian、Ubuntu 和 Fedora。

Android SDK 的 `avdmanager` 要求 JDK 17 或更高版本。Temurin 可选 17、21、25，默认 21。Fedora 41–44 的中国镜像缺少 Temurin 仓库，构建时请显式选择 `--no-cn-mirror` 或使用下表中的 OpenJDK。

| 系统 | OpenJDK 可选版本 | 默认 OpenJDK |
|---|---|---|
| Debian bookworm | 17 | 17 |
| Debian trixie、Fedora 42 / 43 | 21、25 | 21 |
| Ubuntu jammy / noble、Fedora 41 | 17、21、25 | 21 |
| Fedora 44 | 25 | 25 |

显式指定或已保存的 JDK 优先于默认值。构建前会拒绝不支持的组合，不会自动切换发行版。启动和停止已有镜像时也会检查配置中的系统和版本。

## Android SDK 与模拟器

`external/android-profile` 子模块固定到提交 `2d85cdc`。容器启动时，Supervisor 依次安装 SDK、创建 AVD 并启动模拟器。SDK 配置安装命令行工具、platform-tools 和 emulator；AVD 创建下载 profile 选定的系统镜像。这些下载在运行时进行，而非 Docker 构建期间。

`sdk_data` 持久保存 `/home/<user>/Android/Sdk`，`avd_data` 持久保存 `/home/<user>/.android/avd`。两者都是 Compose 管理的命名卷。在 Dev Container 中复用 Features 的项目需要自行配置持久化。

默认 profile 为 `/home/<user>/android-profiles/android.profile`。可设置 `ANDROID_PROFILE` 选择其他 profile，并将文件绑定挂载到容器。它定义系统镜像包前缀、设备定义、显示和模拟器参数。上游脚本按容器架构选择镜像 ABI。模拟器输出位于 `logs/android_stdout.log` 和 `logs/android_stderr.log`。

硬件加速需要可用的 KVM 设备和相应访问权限。Android Linux 模拟器要求 glibc。安装 SDK 工具不等于已经验证每种架构和 profile 都能成功启动。

### KVM 加速

构建镜像时，安装器将用户加入容器内的 `kvm` 组。启动时若用户缺少访问权限，`with-kvm` 会检查 Docker 映射的设备节点，并将私有节点的属组设为 `kvm`。无需迁移系统组或重新登录。请使用 `--device`，不要绑定挂载宿主机的 `/dev` 或 `/dev/kvm`。可在容器内运行 `emulator -accel-check` 检查加速。详见 [KVM 安装与运行规则](features/README.md#安装与运行规则)。

`python3 scripts/build-image.py -S` 自动加载 `docker/compose/docker-compose.kvm.yml`，映射 `/dev/kvm`。在 Dev Container 中复用 Features 的项目必须自行配置设备映射。无需使用特权模式。模拟器加速设置由 Android profile 控制。

手动启动：

```sh
docker compose --env-file .env \
  -f docker/compose/docker-compose.yml \
  -f docker/compose/docker-compose.kvm.yml up -d
```

将 `IMAGE_REF` 设置为完整构建镜像引用（仓库及标签），例如 `android-in-docker:debian-trixie-xfce-openjdk21-snapshot`。宿主没有 `/dev/kvm` 时，只使用基础 Compose 文件，并在 profile 中配置软件加速。

## 发布

在 `.env` 中将 `DOCKER_USERNAME` 设置为镜像仓库命名空间，使用 `docker login` 认证，然后运行：

```sh
python3 scripts/build-image.py -P -m --latest
```

发布会构建并推送 `linux/amd64` 和 `linux/arm64` 镜像。桌面依赖先于 Android 镜像发布，使用相同命名空间和时间戳。`-m` 不会让普通 `-b` 构建变成多平台构建。

## 配置与标签

`.env` 示例：

```dotenv
DOCKER_USERNAME="storytellerf"
VNC_PASSWD="change-this-password"
IMAGE_TAG_TIME="20261007120000"
OPENJDK_VERSION="21"
```

`IMAGE_TAG_TIME` 选择时间戳标签。已有有效值会跨构建复用，`-c` 会刷新它。未配置命名空间时，本地镜像使用不带命名空间的仓库名。

Android 镜像标签格式：

```text
<system>-<version>-<desktop>-<jdk-provider><jdk-version>[-cn]-<label>
```

示例：

- `debian-trixie-xfce-openjdk21-snapshot`
- `debian-trixie-xfce-openjdk21-cn-latest`
- `debian-trixie-xfce-openjdk21-20261007120000`
- `debian-trixie-xfce-temurin21-snapshot`

每次构建都生成时间戳标签。默认启用 `snapshot` 别名；`--latest` 添加 `latest` 别名，`--no-snapshot` 禁用 snapshot 别名。短别名还可省略默认字段，例如 `snapshot`、`cn-snapshot` 和 `temurin21-snapshot`。

## 命令行选项

| 选项 | 说明 |
| --- | --- |
| `-b, --build` | 本地构建桌面依赖和 Android 镜像 |
| `-S, --start` | 启动选定的 Compose 环境 |
| `-T, --stop` | 停止并移除项目容器 |
| `-P, --publish` | 构建并推送多平台镜像及其依赖 |
| `-m, --multi-arch` | 多架构模式，与发布一起使用 |
| `-c, --create-env` | 交互创建或更新 `.env` |
| `-s, --system <system>` | 选择基础系统；限制见上文 |
| `-v, --version <version>` | 选择基础系统版本 |
| `-d, --desktop <xfce\|lxqt\|mate>` | 选择桌面，默认 `xfce` |
| `--jdk-provider <openjdk\|temurin>` | 选择 JDK 提供方，默认 `openjdk` |
| `-j, --jdk-version <version>` | 选择 `17`、`21` 或 `25`，默认值见上表 |
| `-p, --password <password>` | 设置 VNC 密码 |
| `-z, --timezone <timezone>` | 设置时区；未设置时从宿主检测 |
| `--cn-mirror` | 启用中国镜像源和 `cn` 标签 |
| `--no-cn-mirror` | 禁用中国镜像源选择 |
| `--latest` | 添加 `latest` 标签 |
| `--no-snapshot` | 禁用 `snapshot` 标签 |
| `--namespace <namespace>` | 覆盖镜像命名空间，传入空字符串时使用本地镜像 |
| `--config <path>` | 选择配置文件，默认为仓库根目录的 `.env` |
| `--project-name <name>` | 指定 Compose 项目名，用于隔离容器和命名卷 |
| `--desktop-image <image>` | 本地构建时复用指定的桌面镜像 |
| `-h, --help` | 显示命令帮助 |

两个镜像源参数都未提供时，根据选定时区自动选择。

启用 Bash 补全：

```sh
source scripts/completion.bash
android-build --help
```

## Compose 与开发容器

[`docker/compose/docker-compose.yml`](docker/compose/docker-compose.yml) 定义服务和端口、SSH 授权密钥、日志、SDK/AVD 存储、shell 历史和开发缓存。

## Dev Container Features

在其他项目的 Dev Container 中复用工具时，参见 [Features 参考](features/README.md) 中的选项和安装示例。

## 日志与诊断

Android SDK、AVD 和模拟器的 Supervisor 日志挂载在 `./logs`。手动启动的 Appium 将输出写到启动它的终端。

```sh
tail -f ./logs/android_stdout.log ./logs/android_stderr.log
docker compose --env-file .env -f docker/compose/docker-compose.yml -f docker/compose/docker-compose.kvm.yml ps
docker compose --env-file .env -f docker/compose/docker-compose.yml -f docker/compose/docker-compose.kvm.yml exec android bash
docker compose --env-file .env -f docker/compose/docker-compose.yml -f docker/compose/docker-compose.kvm.yml exec android sh -c 'supervisorctl -c "$HOME/supervisor/supervisord.conf" status'
```

这些命令使用默认配置文件和项目名。通过 `--project-name` 启动时，对诊断命令传入相同的项目名。使用基础 Compose 文件手动启动时，省略 KVM 覆盖文件。

使用非默认镜像标签、命名空间或主目录时，保留构建脚本保存的 `IMAGE_REF` 和 `CONTAINER_HOME`。

自动检测端口并打开本地 VNC 客户端：

```sh
./scripts/open-vnc.sh
```

## 仓库布局

| 路径 | 用途 |
| --- | --- |
| `scripts/build-image.py` | 构建、发布、启动和停止入口 |
| `scripts/add-ssh-key.sh` | 向 Dev Container 授权密钥添加公钥 |
| `scripts/open-vnc.sh` | 检测 VNC 端口并启动本地客户端 |
| `base-scripts/` | Appium 启动及 SDK/AVD/模拟器启动顺序 |
| `docker/Dockerfile` | 直接调用工具安装器的镜像构建 |
| `features/` | 可复用的 Java、Node.js、Python、SSH、KVM 和 Appium Features |
| `docker/compose/` | 统一 Compose 配置 |
| `docker/config/supervisor/` | 容器服务配置 |
| `docker/config/appium/` | Appium capabilities 示例 |
| `external/desktop-in-docker/` | 固定版本的上游桌面源码子模块 |
| `external/android-profile/` | 固定版本的 SDK 安装、AVD 创建、启动脚本和 profile |
| `tests/test_build_orchestration.py` | 使用模拟 Docker 的构建编排测试 |
| `tests/smoke_appium.py` | 在运行中的模拟器上验证 UiAutomator2 会话和界面操作 |
| `tests/smoke_features.py` | 真实工具、虚拟环境和 KVM 安装器测试 |
| `tests/test_android_startup.py` | SDK/AVD/模拟器启动顺序与失败处理 |

构建实现和贡献者验证说明见[开发指南](DEVELOPMENT.md)。
