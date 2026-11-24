"""Use the existing comparison harness with v2 document IDs, without editing it."""
from eval import compare_pipelines as harness
from . import MANUALS, QUICK_GUIDES


def main():
    harness.DOCUMENT_IDS = set(MANUALS) | set(QUICK_GUIDES)
    harness.main()


if __name__ == "__main__":
    main()
