"""Open the local UI only once the server answers its health endpoint."""
import time
import urllib.request
import webbrowser

url = 'http://127.0.0.1:8000'
for _ in range(120):
    try:
        with urllib.request.urlopen(url + '/healthz', timeout=1) as response:
            if response.status == 200:
                webbrowser.open(url)
                break
    except OSError:
        time.sleep(1)
