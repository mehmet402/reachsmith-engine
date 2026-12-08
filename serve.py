"""Sunucuda calistir (ortak kullanim):  python serve.py
Ayarlar ortam degiskenlerinden gelir (bkz. DEPLOY.md):
  HOST (varsayilan 127.0.0.1), PORT (varsayilan 8000), APP_USERS / APP_PASSWORD, APP_SECRET_KEY,
  DATA_DIR (veritabani + ciktilar), GOOGLE_PLACES_API_KEY, REOON_API_KEY, ...
Giris tanimli degilse 127.0.0.1 disina acilmayi REDDEDER: arayuz internete sifresiz acilmaz.
"""
import os
import sys

from webui.auth import users_from_env

LOCAL = {"127.0.0.1", "localhost", "::1"}


def main() -> int:
    host = os.environ.get("HOST", "127.0.0.1").strip()
    port = int(os.environ.get("PORT", "8000"))
    users = users_from_env()
    if host not in LOCAL and not users:
        print("HATA: APP_USERS veya APP_PASSWORD tanimli degil. Sifresiz olarak internete acilmaz.", file=sys.stderr)
        return 2
    if users and len((os.environ.get("APP_SECRET_KEY") or "").strip()) < 32:
        print("UYARI: APP_SECRET_KEY en az 32 karakter olmali; yoksa her yeniden baslatmada herkes cikis yapar.",
              file=sys.stderr)
    data_dir = os.environ.get("DATA_DIR")
    if data_dir:
        os.makedirs(os.path.join(data_dir, "output"), exist_ok=True)
        prof = os.environ.get("PROFILES_DIR")
        if prof and not os.path.isdir(prof):
            import shutil
            shutil.copytree(os.path.join(os.path.dirname(os.path.abspath(__file__)), "profiles"), prof)

    from waitress import serve

    from webui.app import create_app

    app = create_app()
    print(f"Reachsmith: http://{host}:{port}  (giris: {'acik, ' + str(len(users)) + ' kullanici' if users else 'KAPALI - yalniz yerel'})")
    serve(app, host=host, port=port, threads=8)
    return 0


if __name__ == "__main__":
    sys.exit(main())
