import sys

VERSION = "1.1.1"


def offer_update():
    import update

    update.cleanup_backups(VERSION)
    try:
        release = update.find_update(VERSION)
        if release is None:
            print("没有新版本，继续用当前版本。")
        elif input(f"发现新版本 {release.tag}，要更新吗？[y/N] ").strip().lower() == "y":
            print("正在下载新版本，请稍等…", flush=True)
            update.install(release, VERSION)
            sys.exit()
    except update.UpdateError as error:
        print(error)


if getattr(sys, "frozen", False):
    print(f"hello v{VERSION}", flush=True)
    if "--updated" not in sys.argv[1:]:
        offer_update()

name = input("你叫什么名字？").strip() or "朋友"
print(f"你好呀，{name}！欢迎你！")
print(f"很高兴认识你，{name}。")
input("按回车键退出…")
