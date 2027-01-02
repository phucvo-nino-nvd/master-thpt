from __future__ import annotations

from pathlib import Path

from common.utils import CONFIG


ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = Path(__file__).resolve().parent / "data"

TEXTBOOK_DIR = ROOT / "artifacts" / "textbooks"
RAW_DIR = TEXTBOOK_DIR / "raw"
REFINED_DIR = TEXTBOOK_DIR / "refined"

KG_DIR = ROOT / "artifacts" / "knowledge_graph"
KNOWLEDGE_GRAPH_PATH = KG_DIR / "knowledge_graph.json"


EXTRACTED_DIR = KG_DIR / "extracted"
EXTRACTION_MODEL = CONFIG["models"]["extract"]
CANONICAL_MODEL = CONFIG["models"]["canonical"]
EMBEDDING_MODEL = CONFIG["models"]["embedding"]
KG_OFFLINE = CONFIG["graph"]["offline"]


CANONICAL_DIR = KG_DIR / "canonical"
GROUP_CACHE_DIR = CANONICAL_DIR / "groups"
GLOBAL_NODES_PATH = CANONICAL_DIR / "global_nodes.json"
NODE_MAPPING_PATH = CANONICAL_DIR / "node_mapping.json"
LOCAL_EDGES_PATH = CANONICAL_DIR / "local_edges.json"
CANONICAL_SUMMARY_PATH = CANONICAL_DIR / "canonicalization_summary.json"


SEMANTIC_DIR = KG_DIR / "semantic"
SEMANTIC_PAIR_DIR = SEMANTIC_DIR / "pairs"
SEMANTIC_EMBEDDING_CACHE_PATH = SEMANTIC_DIR / "embeddings.json"
SEMANTIC_TOP_K = CONFIG["graph"]["semantic_top_k"]
SEMANTIC_MIN_SIMILARITY = CONFIG["graph"]["semantic_min_similarity"]
SEMANTIC_EMBEDDING_BATCH_SIZE = CONFIG["graph"]["semantic_embedding_batch_size"]
SEMANTIC_JUDGE_BATCH_SIZE = CONFIG["graph"]["semantic_judge_batch_size"]


LINK_DIR = KG_DIR / "link"
LINK_PAIR_DIR = LINK_DIR / "pairs"
LINK_CYCLE_DIR = LINK_DIR / "cycles"
LINK_SUMMARY_PATH = KG_DIR / "link_summary.json"
LINK_EMBEDDING_CACHE_PATH = LINK_DIR / "embeddings.json"
LINK_TOP_K = CONFIG["graph"]["link_top_k"]
LINK_MIN_SIMILARITY = CONFIG["graph"]["link_min_similarity"]
LINK_EMBEDDING_BATCH_SIZE = CONFIG["graph"]["link_embedding_batch_size"]
LINK_MODEL = CONFIG["models"].get("link") or CANONICAL_MODEL


NEO4J_DIR = KG_DIR / "neo4j"
