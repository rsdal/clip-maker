import threading
from pathlib import Path

import av

from .proxy import ProxyState, build_proxy, needs_proxy, proxy_path_for


class PickerSession:
    def __init__(self, source: Path, proxy_folder: Path):
        self.source = source
        self.proxy = ProxyState()
        self.media_path = source
        with av.open(str(source)) as container:
            self.duration = container.duration / av.time_base
            video = container.streams.video[0].codec_context
            self.width, self.height = video.width, video.height
            self.audio_tracks = [_describe_track(number, stream)
                                 for number, stream in enumerate(container.streams.audio)]
        threading.Thread(target=self._prepare, args=(proxy_folder,), daemon=True).start()

    def _prepare(self, proxy_folder: Path) -> None:
        try:
            if needs_proxy(self.source):
                self._prepare_proxy(proxy_folder)
            self.proxy.state = "ready"
        except Exception as error:
            self.proxy.state, self.proxy.error = "error", str(error)

    def _prepare_proxy(self, proxy_folder: Path) -> None:
        destination = proxy_path_for(self.source, proxy_folder)
        if not destination.exists():
            build_proxy(self.source, destination, self._set_progress)
        self.media_path = destination

    def _set_progress(self, progress: float) -> None:
        self.proxy.progress = progress


def _describe_track(number: int, stream) -> str:
    layout = stream.layout.name if stream.layout else f"{stream.channels} ch"
    return f"Track {number + 1} ({layout})"
