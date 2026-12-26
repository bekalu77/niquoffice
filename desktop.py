import os, subprocess, webview

SERVER = "http://Niqu-server:8080/app"
ROOT = r"\\Niqu-server\niqu project"
SAFE = "pdf doc docx xls xlsx ppt pptx txt csv rtf odt ods odp jpg jpeg png gif bmp tif tiff webp dwg dxf rvt rfa skp pln ifc mp3 mp4 zip rar 7z".split()

class Api:
    def open(self, path):
        full = os.path.abspath(path)
        if not (os.path.normcase(full) + "\\").startswith(os.path.normcase(ROOT) + "\\"):
            return "Only files inside the niqu project share can be opened."
        try:
            if os.path.isdir(full) or os.path.splitext(full)[1].lower().lstrip(".") in SAFE:
                os.startfile(full)
            elif os.path.isfile(full):
                subprocess.Popen(f'explorer /select,"{full}"')
            else:
                return "Not found. Check that you can reach the server folder."
        except OSError as e:
            return f"Could not open: {e}"
        return ""

webview.settings["ALLOW_DOWNLOADS"] = True
webview.create_window("Niqu Office", SERVER, js_api=Api(), width=1280, height=800, min_size=(800, 500))
webview.start(private_mode=False)
