import av

OUTPUT_RATE = 48000
OUTPUT_FRAME_SIZE = 1024
PEAK_LIMIT = 0.95


class AudioMixer:
    """Mixes the enabled audio tracks into one stereo stream in AAC-sized frames."""

    def __init__(self, streams: list):
        self._graph = av.filter.Graph()
        self._inputs = {stream.index: self._add_input(stream) for stream in streams}
        mix = self._graph.add("amix", f"inputs={len(streams)}:duration=longest:normalize=0")
        for position, source in enumerate(self._inputs.values()):
            source.link_to(mix, 0, position)
        tail = [("alimiter", f"limit={PEAK_LIMIT}"),
                ("aformat", f"sample_fmts=fltp:sample_rates={OUTPUT_RATE}:channel_layouts=stereo"),
                ("asetnsamples", f"n={OUTPUT_FRAME_SIZE}:p=0")]
        current = mix
        for name, arguments in tail:
            node = self._graph.add(name, arguments)
            current.link_to(node)
            current = node
        sink = self._graph.add("abuffersink")
        current.link_to(sink)
        self._graph.configure()

    def push(self, stream_index: int, frame) -> list:
        self._inputs[stream_index].push(frame)
        return self._drain()

    def flush(self) -> list:
        for source in self._inputs.values():
            source.push(None)
        return self._drain()

    def _add_input(self, stream):
        return self._graph.add_abuffer(template=stream)

    def _drain(self) -> list:
        frames = []
        while True:
            try:
                frames.append(self._graph.pull())
            except (av.error.BlockingIOError, av.error.EOFError):
                return frames
