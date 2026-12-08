"""Yerel web arayuzunu ac:  python web.py   ->  http://127.0.0.1:5000  (yalniz bu bilgisayardan erisilir)"""
import webbrowser
from threading import Timer

from webui.app import create_app

if __name__ == "__main__":
    app = create_app()
    url = "http://127.0.0.1:5000"
    print(f"Reachsmith arayuzu: {url}  (kapatmak icin Ctrl+C)")
    Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=5000, debug=False)
