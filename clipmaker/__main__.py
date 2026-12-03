from .dependencies import require_dependencies

require_dependencies()

from .cli import main  # noqa: E402

main()
