from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from knowledge import KnowledgeBase


if __name__ == "__main__":
    kb = KnowledgeBase()
    result = kb.refresh()
    print(result["message"])
    print(f"已索引文档: {result['documents']}")
    print(f"文本片段: {result['chunks']}")
    print(f"跳过文件: {result['skipped']}")
    print(f"错误文件: {result['errors']}")
