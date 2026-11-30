"""Jupeter-v0(HTCA) 추론 래퍼: 입력 스키마 → 텐서 → 모델 → 출력 스키마.

모델에 헤드가 없는 출력 칸은 None으로 둔다(schema.py 참고).
"""

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
import torch

from prediction import features as F
from prediction.htca.model import HTCAModel
from prediction.schema import (
    EVIDENCE_TYPES,
    FIN_ACCOUNTS,
    PRELIM_METRICS,
    CellPointer,
    ContextPointerItem,
    Direction,
    GroundingPointers,
    LabelProbs,
    ModelInfo,
    OpinionPrediction,
    PredictionInput,
    PredictionOutput,
    TargetPrice,
    TopCell,
    TuplePrediction,
)
from prediction.text import extract_table_row_scalars, extract_text_scalars, mask_for_deberta

# 재현을 위해 revision(커밋 해시)을 고정한다. 모델을 바꿀 때는 해시를 함께 바꾼다.
DEFAULT_MODEL_REPO = "skala3-telescope/Jupeter-v0"
DEFAULT_MODEL_REVISION = "735a9342751ff64ee4cd30da5bfeeed75fc143f1"
DEFAULT_EMBED_MODEL = "skala3-telescope/kf_deberta_ft-finale"
DEFAULT_EMBED_REVISION = "7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa"
CHECKPOINT_FILE = "best_htca.pt"

TP_NAMES = ("DOWN", "KEEP", "UP")
SURPRISE_NAMES = ("BEAT", "INLINE", "MISS")
TOP_CELLS = 5

# 문장 목록 → [n, 768] 정규화된 임베딩
EmbedFn = Callable[[list[str]], np.ndarray]


@dataclass(frozen=True)
class Checkpoint:
    model: HTCAModel
    broker_vocab: dict[str, int]
    induty_vocab: dict[str, int]
    nb_threshold: float


def load_checkpoint(path: str, device: torch.device) -> Checkpoint:
    """체크포인트를 읽는다. numpy 배열만 허용하고 그 밖의 pickle 객체는 거절한다."""
    from numpy._core.multiarray import _reconstruct

    allow: list[Any] = [
        (_reconstruct, "numpy.core.multiarray._reconstruct"),
        (np.ndarray, "numpy.ndarray"),
        (np.dtype, "numpy.dtype"),
        *(type(np.dtype(t)) for t in ("float32", "float64", "int64")),
    ]
    with torch.serialization.safe_globals(allow):
        ck = torch.load(path, map_location="cpu", weights_only=True)
    model = HTCAModel(
        ple_bins=ck["ple_bins"],
        n_brokers=len(ck["broker_vocab"]),
        n_induties=len(ck["induty_vocab"]),
        **ck["config"],
    )
    model.load_state_dict(ck["model_state"], strict=True)
    model.to(device).eval()
    return Checkpoint(model, ck["broker_vocab"], ck["induty_vocab"], float(ck["val_metrics"].get("nb_threshold", 0.5)))


def pick_device() -> torch.device:
    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


class Predictor:
    def __init__(
        self,
        checkpoint: Checkpoint,
        embed_fn: EmbedFn,
        info: ModelInfo,
        device: torch.device | None = None,
    ) -> None:
        self.ck = checkpoint
        self.embed_fn = embed_fn
        self.info = info
        self.device = device or next(checkpoint.model.parameters()).device

    @classmethod
    def from_hub(
        cls,
        repo: str | None = None,
        revision: str | None = None,
        embed_model: str | None = None,
        embed_revision: str | None = None,
        device: torch.device | None = None,
    ) -> "Predictor":
        """Hugging Face에서 체크포인트와 임베더를 받는다. 인자가 없으면 환경변수, 그다음 고정 기본값을 쓴다."""
        from huggingface_hub import hf_hub_download
        from sentence_transformers import SentenceTransformer

        repo = repo or os.environ.get("PREDICTION_MODEL_REPO") or DEFAULT_MODEL_REPO
        revision = revision or os.environ.get("PREDICTION_MODEL_REVISION") or DEFAULT_MODEL_REVISION
        embed_model = embed_model or os.environ.get("PREDICTION_EMBED_MODEL") or DEFAULT_EMBED_MODEL
        embed_revision = embed_revision or os.environ.get("PREDICTION_EMBED_REVISION") or DEFAULT_EMBED_REVISION
        device = device or pick_device()

        path = hf_hub_download(repo, CHECKPOINT_FILE, revision=revision)
        ck = load_checkpoint(path, device)
        embedder = SentenceTransformer(embed_model, revision=embed_revision, device=str(device))

        def embed(texts: list[str]) -> np.ndarray:
            return embedder.encode(
                texts, batch_size=64, show_progress_bar=False, normalize_embeddings=True, convert_to_numpy=True
            )

        info = ModelInfo(name=repo, revision=revision, embed_model=embed_model, embed_revision=embed_revision)
        return cls(ck, embed, info, device)

    # ---------- 텐서 조립

    def _context(self, inp: PredictionInput) -> tuple[dict[str, np.ndarray], list[str]]:
        chunks = F.select_chunks(inp.input_2_chunks, inp.as_of_date)
        if not chunks:
            # 문맥이 없으면 패딩 하나만 넣는다. 모델이 '문맥 없음' 토큰으로 처리한다
            return {
                "ctx_emb": np.zeros((1, F.EMB_DIM), np.float32),
                "ctx_num": np.zeros((1, 3), np.float32),
                "ctx_num_mask": np.zeros((1, 2), np.float32),
                "ctx_src": np.zeros(1, np.int64),
                "ctx_days": np.zeros(1, np.float32),
                "ctx_pad_mask": np.ones(1, bool),
            }, []
        emb = np.asarray(self.embed_fn([mask_for_deberta(c.text, inp.stock_name) for c in chunks]), np.float32)
        if emb.shape != (len(chunks), F.EMB_DIM):
            raise ValueError(f"임베딩 모양이 다릅니다: {emb.shape}")
        nums = np.array(
            [
                extract_table_row_scalars(c.text, c.values) if c.source_type == "IR_TABLE" else extract_text_scalars(c.text)
                for c in chunks
            ],
            np.float32,
        )
        ctx = {
            "ctx_emb": emb,
            "ctx_num": np.nan_to_num(nums),
            "ctx_num_mask": (~np.isnan(nums[:, :2])).astype(np.float32),
            "ctx_src": np.array([F.SRC_CODE[c.source_type] for c in chunks], np.int64),
            "ctx_days": np.array([F.days_before(inp.as_of_date, c.published_date) for c in chunks], np.float32),
            "ctx_pad_mask": np.zeros(len(chunks), bool),
        }
        return ctx, [c.chunk_id for c in chunks]

    def build_batch(self, inp: PredictionInput) -> tuple[dict[str, torch.Tensor], list[str], list[str]]:
        """입력 한 건 → 배치 크기 1의 모델 입력, 문맥 순서의 chunk_id, 경고."""
        dash = inp.input_1_dashboard
        fin = F.build_fin(dash)
        x_pre, m_pre, s_pre = F.build_prelim(dash.prelim, inp.as_of_date)
        x_price, m_price, prev_op = F.build_price(inp.price_history, inp.prev_report, inp.as_of_date)
        trig_id, angle = F.build_lever(inp.lever)
        ctx, chunk_ids = self._context(inp)

        # 사전에 없는 값은 1(학습 때 규칙), 증권사 미지정은 0
        broker_id = 0 if inp.lever.broker_code is None else self.ck.broker_vocab.get(str(inp.lever.broker_code), 1)
        induty_id = self.ck.induty_vocab.get(str(inp.induty_code or "UNK")[:3], 1)

        arrays: dict[str, Any] = {
            "x_fin": fin.x, "x_fin_mask": fin.mask, "x_fin_sign": fin.sign,
            "x_prelim": x_pre, "x_prelim_mask": m_pre, "x_prelim_sign": s_pre,
            "x_price": x_price, "x_price_mask": m_price,
            "prev_op_id": np.int64(prev_op), "trig_id": np.int64(trig_id), "angle_vec": angle,
            "broker_id": np.int64(broker_id), "induty_id": np.int64(induty_id),
            **ctx,
        }
        batch = {k: torch.as_tensor(v)[None].to(self.device) for k, v in arrays.items()}

        warnings = list(fin.warnings)
        if m_price[:11].sum() == 0:
            warnings.append("주가 입력이 없어 주가 관련 칸이 모두 비었습니다")
        if inp.prev_report is None or inp.prev_report.goal_price is None:
            warnings.append("직전 목표가가 없어 목표가 변화 방향의 기준점이 없습니다")
        if len(inp.input_2_chunks) > len(chunk_ids):
            warnings.append(f"청크 {len(inp.input_2_chunks)}개 중 {len(chunk_ids)}개만 모델에 넣었습니다")
        return batch, chunk_ids, warnings

    # ---------- 추론

    @torch.no_grad()
    def predict(self, inp: PredictionInput | dict[str, Any]) -> PredictionOutput:
        if not isinstance(inp, PredictionInput):
            inp = PredictionInput.model_validate(inp)
        batch, chunk_ids, warnings = self.build_batch(inp)
        out = self.ck.model(batch)

        tp = torch.softmax(out["logits_tp"][0].float(), -1).cpu().numpy()
        sur = torch.softmax(out["logits_sur"][0].float(), -1).cpu().numpy()
        nb = float(torch.sigmoid(out["logit_nb"][0].float()).cpu())
        ev = torch.sigmoid(out["logits_ev"][0].float()).cpu().numpy()
        ptr = out["ptr_mean"][0].float().cpu().numpy()  # [21] = 재무 16계정 + 잠정 5지표
        ctx_ptr = out["ctx_ptr_mean"][0].float().cpu().numpy()

        dash = inp.input_1_dashboard
        prelim_period = dash.prelim.period if dash.prelim is not None else None
        cells = [TopCell(table="fin_grid", account=a, period=None, weight=float(ptr[i])) for i, a in enumerate(FIN_ACCOUNTS)]
        cells += [
            TopCell(table="prelim", account=m, period=prelim_period, weight=float(ptr[len(FIN_ACCOUNTS) + i]))
            for i, m in enumerate(PRELIM_METRICS)
        ]
        top = sorted((c for c in cells if c.weight > 0), key=lambda c: -c.weight)[:TOP_CELLS]

        context_pointer = sorted(
            (ContextPointerItem(chunk_id=cid, weight=float(ctx_ptr[i])) for i, cid in enumerate(chunk_ids)),
            key=lambda c: -c.weight,
        )

        return PredictionOutput(
            tuple_prediction=TuplePrediction(
                opinion=OpinionPrediction(
                    label="NON_BUY" if nb >= self.ck.nb_threshold else "BUY",
                    probs={"BUY": 1.0 - nb, "HOLD": None, "SELL": None},
                    non_buy_prob=nb,
                ),
                target_price=TargetPrice(
                    predicted_price=None,
                    predicted_return_pct=None,
                    base_current_price=dash.current_price,
                    direction=Direction(
                        label=TP_NAMES[int(tp.argmax())], probs={n: float(p) for n, p in zip(TP_NAMES, tp)}
                    ),
                ),
                analysis_type=None,
                agenda_weights=None,
                evidence_types={n: float(p) for n, p in zip(EVIDENCE_TYPES, ev)},
                surprise=LabelProbs(
                    label=SURPRISE_NAMES[int(sur.argmax())], probs={n: float(p) for n, p in zip(SURPRISE_NAMES, sur)}
                ),
            ),
            grounding_pointers=GroundingPointers(
                cell_pointer=CellPointer(
                    top_cells=top,
                    fin_heatmap_2d=None,
                    prelim_weights={m: float(ptr[len(FIN_ACCOUNTS) + i]) for i, m in enumerate(PRELIM_METRICS)},
                    account_weights={a: float(ptr[i]) for i, a in enumerate(FIN_ACCOUNTS)},
                ),
                context_pointer=context_pointer,
            ),
            model=self.info.model_copy(update={"warnings": warnings}),
        )
