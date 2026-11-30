"""HTCA From-Scratch Architecture (v1.1 - Post-Training Policy Capable):
- SharedNumEncoder: Piecewise Linear Encoding (PLE) + 6-state sign embedding shared across Fin, Prelim, and Text/IR numbers
- FinDashboardEncoder: 16 fin accounts x Q quarters + 5 prelim -> Cross-Account Transformer (SwiGLU + DropPath) -> 21 slots
- ContextSetEncoder: Hybrid [DeBERTa(768) || SharedNumEncoder || source || decay] -> Context Interaction Transformer -> M_ctx
- LeverConditionedDecoder: AdaLN-Zero + Self-Attn + Context Pointer Cross-Attn + Fin Pointer Cross-Attn + SwiGLU
"""
from typing import Dict, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

PRESET_CONFIGS = {
    "base": {
        "d_model": 256,
        "d_num": 64,
        "n_heads": 8,
        "n_fin_layers": 1,
        "n_ctx_layers": 1,
        "n_layers": 3,
        "dropout": 0.10,
        "drop_path": 0.05,
    },
    "large": {
        "d_model": 448,
        "d_num": 96,
        "n_heads": 8,
        "n_fin_layers": 2,
        "n_ctx_layers": 3,
        "n_layers": 5,
        "dropout": 0.10,
        "drop_path": 0.15,
    },
}


class DropPath(nn.Module):
    """Stochastic Depth per sample for regularizing deeper Transformer stacks."""

    def __init__(self, drop_prob: float = 0.0):
        super().__init__()
        self.drop_prob = float(drop_prob)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if self.drop_prob == 0.0 or not self.training:
            return x
        keep_prob = 1.0 - self.drop_prob
        shape = (x.shape[0],) + (1,) * (x.ndim - 1)
        rand = x.new_empty(shape).bernoulli_(keep_prob)
        return x.div(keep_prob) * rand


class SwiGLU(nn.Module):
    """SwiGLU Feed-Forward Network (LLaMA/PaLM style, 8/3 hidden expansion)."""

    def __init__(self, d_model: int, dropout: float = 0.1):
        super().__init__()
        hidden = int((d_model * 8) / 3)
        hidden = ((hidden + 31) // 32) * 32  # multiple of 32 for Tensor Core efficiency
        self.w12 = nn.Linear(d_model, 2 * hidden)
        self.w3 = nn.Linear(hidden, d_model)
        self.drop = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x1, x2 = self.w12(x).chunk(2, dim=-1)
        return self.drop(self.w3(F.silu(x1) * x2))


class PreLNEncoderBlock(nn.Module):
    """Pre-LN Self-Attention + SwiGLU + DropPath block for Cross-Account and Context-Interaction reasoning."""

    def __init__(self, d_model: int, n_heads: int, dropout: float = 0.1, drop_path: float = 0.1):
        super().__init__()
        self.norm1 = nn.LayerNorm(d_model)
        self.attn = nn.MultiheadAttention(d_model, n_heads, dropout=dropout, batch_first=True)
        self.dp1 = DropPath(drop_path)
        self.norm2 = nn.LayerNorm(d_model)
        self.ffn = SwiGLU(d_model, dropout=dropout)
        self.dp2 = DropPath(drop_path)

    def forward(self, x: torch.Tensor, key_padding_mask: torch.Tensor) -> torch.Tensor:
        h = self.norm1(x)
        attn_out = self.attn(h, h, h, key_padding_mask=key_padding_mask, need_weights=False)[0]
        x = x + self.dp1(attn_out)
        x = x + self.dp2(self.ffn(self.norm2(x)))
        # Zero out padded positions cleanly to prevent drift across layers
        x = x.masked_fill(key_padding_mask.unsqueeze(-1), 0.0)
        return x


class PiecewiseLinearEncoder(nn.Module):
    """Gorishniy et al. (NeurIPS 2022) Piecewise Linear Encoding for continuous scalars."""

    def __init__(self, bin_edges: torch.Tensor):
        super().__init__()
        self.register_buffer("edges", bin_edges.float())
        widths = (bin_edges[..., 1:] - bin_edges[..., :-1]).clamp(min=1e-5)
        self.register_buffer("widths", widths.float())

    def forward(self, x: torch.Tensor, valid_mask: torch.Tensor) -> torch.Tensor:
        diff = x.unsqueeze(-1) - self.edges[..., :-1]
        ple = (diff / self.widths).clamp(0.0, 1.0)
        return ple * valid_mask.unsqueeze(-1).to(ple.dtype)


class SharedNumEncoder(nn.Module):
    """Shared numerical representation across Fin grid, Prelim flash figures, and Text/IR extracted numbers."""

    def __init__(
        self,
        amt_edges: np.ndarray,
        pct_edges: np.ndarray,
        share_edges: np.ndarray,
        diff_edges: np.ndarray,
        d_num: int = 96,
    ):
        super().__init__()
        self.d_num = d_num
        self.ple_amt = PiecewiseLinearEncoder(torch.from_numpy(amt_edges))
        self.ple_pct = PiecewiseLinearEncoder(torch.from_numpy(pct_edges))
        self.ple_share = PiecewiseLinearEncoder(torch.from_numpy(share_edges))
        self.ple_diff = PiecewiseLinearEncoder(torch.from_numpy(diff_edges))

        k_bins = len(amt_edges) - 1
        self.sign_emb = nn.Embedding(6, 24)
        self.proj_amt = nn.Sequential(nn.Linear(k_bins + 24, d_num), nn.SiLU(), nn.Linear(d_num, d_num))
        self.proj_pct = nn.Sequential(nn.Linear(k_bins + 24, d_num), nn.SiLU(), nn.Linear(d_num, d_num))
        self.proj_share = nn.Sequential(nn.Linear(k_bins, d_num), nn.SiLU(), nn.Linear(d_num, d_num))
        self.proj_diff = nn.Sequential(nn.Linear(k_bins, d_num), nn.SiLU(), nn.Linear(d_num, d_num))

    def encode_amt(self, val: torch.Tensor, mask: torch.Tensor, sign_code: torch.Tensor) -> torch.Tensor:
        ple = self.ple_amt(val, mask)
        se = self.sign_emb(sign_code.long().clamp(0, 5))
        return self.proj_amt(torch.cat([ple, se], dim=-1))

    def encode_pct(self, val: torch.Tensor, mask: torch.Tensor, sign_code: torch.Tensor) -> torch.Tensor:
        ple = self.ple_pct(val, mask)
        se = self.sign_emb(sign_code.long().clamp(0, 5))
        return self.proj_pct(torch.cat([ple, se], dim=-1))

    def encode_share(self, val: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        return self.proj_share(self.ple_share(val, mask))

    def encode_diff(self, val: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        return self.proj_diff(self.ple_diff(val, mask))


class FinDashboardEncoder(nn.Module):
    """Encodes [B, Q, 16, 6] fin + [B, 5, 5] prelim -> Temporal Conv -> Cross-Account Transformer -> 21 slots."""

    def __init__(
        self,
        shared_num: SharedNumEncoder,
        d_model: int = 448,
        n_heads: int = 8,
        n_fin_layers: int = 2,
        dropout: float = 0.1,
        drop_path: float = 0.1,
    ):
        super().__init__()
        self.shared_num = shared_num
        d_num = shared_num.d_num

        self.cell_proj = nn.Sequential(
            nn.Linear(5 * d_num + 1, d_model),
            nn.LayerNorm(d_model),
            nn.SiLU(),
        )
        self.temp_conv1 = nn.Conv1d(d_model, d_model, kernel_size=3, padding=1, groups=4)
        self.temp_conv2 = nn.Conv1d(d_model, d_model, kernel_size=3, padding=1, groups=4)
        self.temp_norm = nn.LayerNorm(d_model)
        self.attn_pool = nn.Linear(d_model, 1)

        self.prelim_proj = nn.Sequential(
            nn.Linear(3 * d_num + 2, d_model),
            nn.LayerNorm(d_model),
            nn.SiLU(),
            nn.Linear(d_model, d_model),
        )

        self.slot_emb = nn.Embedding(21, d_model)
        self.null_fin_token = nn.Parameter(torch.randn(1, 1, d_model) * 0.02)

        self.cross_account_layers = nn.ModuleList([
            PreLNEncoderBlock(d_model=d_model, n_heads=n_heads, dropout=dropout, drop_path=drop_path)
            for _ in range(n_fin_layers)
        ])
        self.out_norm = nn.LayerNorm(d_model)

    @staticmethod
    def _pct_sign(val: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        s = torch.zeros_like(val, dtype=torch.long)
        s = torch.where((mask > 0) & (val > 0), torch.ones_like(s), s)
        s = torch.where((mask > 0) & (val == 0), torch.full_like(s, 2), s)
        s = torch.where((mask > 0) & (val < 0), torch.full_like(s, 3), s)
        return s

    def forward(
        self,
        x_fin: torch.Tensor,
        x_fin_mask: torch.Tensor,
        x_fin_sign: torch.Tensor,
        x_pre: torch.Tensor,
        x_pre_mask: torch.Tensor,
        x_pre_sign: torch.Tensor,
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        B, Q, A, _ = x_fin.shape
        e_amt = self.shared_num.encode_amt(x_fin[..., 0], x_fin_mask[..., 0], x_fin_sign)
        e_yoy = self.shared_num.encode_pct(x_fin[..., 1], x_fin_mask[..., 1], self._pct_sign(x_fin[..., 1], x_fin_mask[..., 1]))
        e_qoq = self.shared_num.encode_pct(x_fin[..., 2], x_fin_mask[..., 2], self._pct_sign(x_fin[..., 2], x_fin_mask[..., 2]))
        e_shr = self.shared_num.encode_share(x_fin[..., 3], x_fin_mask[..., 3])
        e_dif = self.shared_num.encode_diff(x_fin[..., 4], x_fin_mask[..., 4])
        ytd_flag = x_fin[..., 5:6]

        cell = self.cell_proj(torch.cat([e_amt, e_yoy, e_qoq, e_shr, e_dif, ytd_flag], dim=-1))
        c_ba = cell.permute(0, 2, 3, 1).reshape(B * A, -1, Q)
        c_ba = c_ba + F.silu(self.temp_conv1(c_ba))
        c_ba = c_ba + F.silu(self.temp_conv2(c_ba))
        c_ba = self.temp_norm(c_ba.transpose(1, 2))

        q_valid = (x_fin[..., 5] > 0).permute(0, 2, 1).reshape(B * A, Q)
        recency = torch.linspace(-1.0, 0.0, Q, device=x_fin.device, dtype=c_ba.dtype).unsqueeze(0)
        scores = self.attn_pool(c_ba).squeeze(-1) + recency
        scores = scores.masked_fill(~q_valid, -1e4)
        weights = torch.softmax(scores, dim=-1) * q_valid.to(c_ba.dtype)
        weights = weights / weights.sum(dim=-1, keepdim=True).clamp(min=1e-6)
        fin_tokens = (weights.unsqueeze(-1) * c_ba).sum(dim=1) + 0.5 * c_ba[:, -1, :]
        fin_tokens = fin_tokens.reshape(B, A, -1)
        fin_slot_valid = q_valid.any(dim=-1).reshape(B, A)

        p_amt = self.shared_num.encode_amt(x_pre[..., 0], x_pre_mask[..., 0], x_pre_sign)
        p_yoy = self.shared_num.encode_pct(x_pre[..., 1], x_pre_mask[..., 1], self._pct_sign(x_pre[..., 1], x_pre_mask[..., 1]))
        p_qoq = self.shared_num.encode_pct(x_pre[..., 2], x_pre_mask[..., 2], self._pct_sign(x_pre[..., 2], x_pre_mask[..., 2]))
        pre_tokens = self.prelim_proj(torch.cat([p_amt, p_yoy, p_qoq, x_pre[..., 3:5]], dim=-1))
        pre_slot_valid = x_pre[..., 4] > 0

        real_tokens = torch.cat([fin_tokens, pre_tokens], dim=1)
        slot_ids = torch.arange(21, device=x_fin.device)
        real_tokens = real_tokens + self.slot_emb(slot_ids).unsqueeze(0)
        real_valid = torch.cat([fin_slot_valid, pre_slot_valid], dim=1)

        null_tok = self.null_fin_token.expand(B, 1, -1)
        all_tokens = torch.cat([real_tokens, null_tok], dim=1)
        null_valid = ~real_valid.any(dim=1, keepdim=True)
        pad_mask = ~torch.cat([real_valid, null_valid], dim=1)

        # Cross-Account Interaction Reasoning (e.g., Revenue vs OPM vs SGA vs CapEx/Debt)
        for blk in self.cross_account_layers:
            all_tokens = blk(all_tokens, pad_mask)
        all_tokens = self.out_norm(all_tokens)
        return all_tokens, pad_mask


class ContextSetEncoder(nn.Module):
    """Projects hybrid tokens and runs Context-to-Context Interaction Transformer across News/IR/PrevAR."""

    def __init__(
        self,
        shared_num: SharedNumEncoder,
        d_model: int = 448,
        n_heads: int = 8,
        n_ctx_layers: int = 3,
        dropout: float = 0.1,
        drop_path: float = 0.1,
    ):
        super().__init__()
        self.shared_num = shared_num
        d_num = shared_num.d_num
        self.src_emb = nn.Embedding(6, 24)
        self.decay_proj = nn.Sequential(nn.Linear(2, 24), nn.SiLU())
        in_dim = 768 + 2 * d_num + 24 + 24
        self.proj = nn.Sequential(
            nn.Linear(in_dim, d_model),
            nn.LayerNorm(d_model),
            nn.SiLU(),
            nn.Dropout(dropout),
            nn.Linear(d_model, d_model),
        )
        self.empty_ctx_token = nn.Parameter(torch.randn(1, 1, d_model) * 0.02)
        self.interaction_layers = nn.ModuleList([
            PreLNEncoderBlock(d_model=d_model, n_heads=n_heads, dropout=dropout, drop_path=drop_path)
            for _ in range(n_ctx_layers)
        ])
        self.out_norm = nn.LayerNorm(d_model)

    def forward(
        self,
        ctx_emb: torch.Tensor,
        ctx_num: torch.Tensor,
        ctx_num_mask: torch.Tensor,
        ctx_src: torch.Tensor,
        ctx_days: torch.Tensor,
        ctx_pad_mask: torch.Tensor,
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        B, L, _ = ctx_emb.shape
        pct_val, amt_val, turn = ctx_num[..., 0], ctx_num[..., 1], ctx_num[..., 2]
        pct_m, amt_m = ctx_num_mask[..., 0], ctx_num_mask[..., 1]

        pct_sign = FinDashboardEncoder._pct_sign(pct_val, pct_m)
        pct_sign = torch.where(turn > 0.5, torch.full_like(pct_sign, 4), pct_sign)
        pct_sign = torch.where(turn < -0.5, torch.full_like(pct_sign, 5), pct_sign)
        amt_sign = FinDashboardEncoder._pct_sign(amt_val, amt_m)

        e_pct = self.shared_num.encode_pct(pct_val, pct_m, pct_sign)
        e_amt = self.shared_num.encode_amt(amt_val, amt_m, amt_sign)
        e_src = self.src_emb(ctx_src.long().clamp(0, 5))

        log_d = torch.log1p(ctx_days.clamp(min=0.0))
        inv_d = 1.0 / (1.0 + ctx_days.clamp(min=0.0) / 7.0)
        e_dec = self.decay_proj(torch.stack([log_d, inv_d], dim=-1))

        h = self.proj(torch.cat([ctx_emb.to(e_pct.dtype), e_pct, e_amt, e_src, e_dec], dim=-1))
        empty_tok = self.empty_ctx_token.expand(B, 1, -1)
        h_out = torch.cat([empty_tok, h], dim=1)
        empty_mask = torch.zeros((B, 1), dtype=torch.bool, device=ctx_emb.device)
        mask_out = torch.cat([empty_mask, ctx_pad_mask], dim=1)

        for blk in self.interaction_layers:
            h_out = blk(h_out, mask_out)
        h_out = self.out_norm(h_out)
        return h_out, mask_out


class PriceAnchorEncoder(nn.Module):
    """PLE + SwiGLU encoder for strictly t-1 price momentum and previous TP gap [B, 12]."""

    def __init__(self, price_edges: np.ndarray, d_model: int = 448, dropout: float = 0.1):
        super().__init__()
        self.ple = PiecewiseLinearEncoder(torch.from_numpy(price_edges))
        c_dim, k_bins = price_edges.shape[0], price_edges.shape[1] - 1
        self.prev_op_emb = nn.Embedding(5, 24)
        self.in_proj = nn.Sequential(
            nn.Linear(c_dim * (k_bins + 1) + 24, d_model),
            nn.LayerNorm(d_model),
        )
        self.ffn = SwiGLU(d_model, dropout=dropout)
        self.out_norm = nn.LayerNorm(d_model)

    def forward(self, x_price: torch.Tensor, x_price_mask: torch.Tensor, prev_op_id: torch.Tensor) -> torch.Tensor:
        ple = self.ple(x_price, x_price_mask).flatten(start_dim=1)
        op_e = self.prev_op_emb(prev_op_id.long().clamp(0, 4))
        h = self.in_proj(torch.cat([ple, x_price_mask.to(ple.dtype), op_e], dim=-1))
        return self.out_norm(h + self.ffn(h))


class HTCADecoderLayer(nn.Module):
    """AdaLN-Zero Conditioning + Self-Attn + Context Pointer Cross-Attn + Fin Pointer Cross-Attn + SwiGLU."""

    def __init__(self, d_model: int = 448, n_heads: int = 8, dropout: float = 0.1, drop_path: float = 0.15):
        super().__init__()
        self.self_attn = nn.MultiheadAttention(d_model, n_heads, dropout=dropout, batch_first=True)
        self.ctx_attn = nn.MultiheadAttention(d_model, n_heads, dropout=dropout, batch_first=True)
        self.fin_attn = nn.MultiheadAttention(d_model, n_heads, dropout=dropout, batch_first=True)
        self.ffn = SwiGLU(d_model, dropout=dropout)

        self.dp1 = DropPath(drop_path)
        self.dp2 = DropPath(drop_path)
        self.dp3 = DropPath(drop_path)
        self.dp4 = DropPath(drop_path)

        self.norm1 = nn.LayerNorm(d_model, elementwise_affine=False)
        self.norm2 = nn.LayerNorm(d_model, elementwise_affine=False)
        self.norm3 = nn.LayerNorm(d_model, elementwise_affine=False)
        self.norm4 = nn.LayerNorm(d_model, elementwise_affine=False)

        self.ada_proj = nn.Sequential(nn.SiLU(), nn.Linear(d_model, 8 * d_model))
        nn.init.zeros_(self.ada_proj[-1].weight)
        nn.init.zeros_(self.ada_proj[-1].bias)

    @staticmethod
    def _mod(x: torch.Tensor, gamma: torch.Tensor, beta: torch.Tensor) -> torch.Tensor:
        return x * (1.0 + gamma.unsqueeze(1)) + beta.unsqueeze(1)

    def forward(
        self,
        q: torch.Tensor,
        cond: torch.Tensor,
        m_ctx: torch.Tensor,
        ctx_mask: torch.Tensor,
        m_fin: torch.Tensor,
        fin_mask: torch.Tensor,
        return_pointers: bool = False,
    ) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        g1, b1, g2, b2, g3, b3, g4, b4 = self.ada_proj(cond).chunk(8, dim=-1)

        q1 = self._mod(self.norm1(q), g1, b1)
        q = q + self.dp1(self.self_attn(q1, q1, q1, need_weights=False)[0])

        q2 = self._mod(self.norm2(q), g2, b2)
        ctx_out, ctx_w = self.ctx_attn(
            q2, m_ctx, m_ctx, key_padding_mask=ctx_mask,
            need_weights=return_pointers, average_attn_weights=True,
        )
        q = q + self.dp2(ctx_out)

        q3 = self._mod(self.norm3(q), g3, b3)
        fin_out, fin_w = self.fin_attn(
            q3, m_fin, m_fin, key_padding_mask=fin_mask,
            need_weights=return_pointers, average_attn_weights=True,
        )
        q = q + self.dp3(fin_out)

        q4 = self._mod(self.norm4(q), g4, b4)
        q = q + self.dp4(self.ffn(q4))
        return q, fin_w, ctx_w


class HTCAModel(nn.Module):
    """Full HTCA v1.1 Multi-Task Policy Architecture with Dual Intrinsic Pointers (Fin + Context)."""

    def __init__(
        self,
        ple_bins: Dict[str, np.ndarray],
        n_brokers: int,
        n_induties: int,
        d_model: int = 448,
        d_num: int = 96,
        n_heads: int = 8,
        n_fin_layers: int = 2,
        n_ctx_layers: int = 3,
        n_layers: int = 5,
        dropout: float = 0.1,
        drop_path: float = 0.15,
    ):
        super().__init__()
        self.shared_num = SharedNumEncoder(
            amt_edges=ple_bins["amt_bins"],
            pct_edges=ple_bins["pct_bins"],
            share_edges=ple_bins["share_bins"],
            diff_edges=ple_bins["share_diff_bins"],
            d_num=d_num,
        )
        self.fin_enc = FinDashboardEncoder(
            self.shared_num, d_model=d_model, n_heads=n_heads,
            n_fin_layers=n_fin_layers, dropout=dropout, drop_path=drop_path * 0.5,
        )
        self.ctx_enc = ContextSetEncoder(
            self.shared_num, d_model=d_model, n_heads=n_heads,
            n_ctx_layers=n_ctx_layers, dropout=dropout, drop_path=drop_path * 0.7,
        )
        self.price_enc = PriceAnchorEncoder(ple_bins["price_bins"], d_model=d_model, dropout=dropout)

        self.trig_emb = nn.Embedding(6, d_model)
        self.angle_proj = nn.Linear(9, d_model)
        self.broker_emb = nn.Embedding(n_brokers + 2, d_model)
        self.induty_emb = nn.Embedding(n_induties + 2, d_model)
        self.cond_mlp = nn.Sequential(
            nn.LayerNorm(d_model),
            nn.SiLU(),
            nn.Linear(d_model, d_model),
        )

        self.task_queries = nn.Parameter(torch.randn(1, 14, d_model) * 0.02)
        dp_rates = np.linspace(0.02, drop_path, n_layers).tolist()
        self.layers = nn.ModuleList([
            HTCADecoderLayer(d_model=d_model, n_heads=n_heads, dropout=dropout, drop_path=dp_rates[i])
            for i in range(n_layers)
        ])
        self.final_norm = nn.LayerNorm(d_model)

        self.tp_gate = nn.Linear(2 * d_model, d_model)
        self.tp_head = nn.Sequential(nn.LayerNorm(d_model), SwiGLU(d_model, dropout=dropout), nn.Linear(d_model, 3))
        self.nb_head = nn.Sequential(nn.Linear(2 * d_model, d_model // 2), nn.SiLU(), nn.Linear(d_model // 2, 1))
        self.sur_head = nn.Sequential(nn.LayerNorm(d_model), nn.Linear(d_model, 3))
        self.ev_weight = nn.Parameter(torch.randn(11, d_model) * 0.02)
        self.ev_bias = nn.Parameter(torch.zeros(11))

    def count_parameters(self) -> int:
        return sum(p.numel() for p in self.parameters() if p.requires_grad)

    def forward(self, batch: Dict[str, torch.Tensor]) -> Dict[str, torch.Tensor]:
        m_fin, fin_mask = self.fin_enc(
            batch["x_fin"], batch["x_fin_mask"], batch["x_fin_sign"],
            batch["x_prelim"], batch["x_prelim_mask"], batch["x_prelim_sign"],
        )
        m_ctx, ctx_mask = self.ctx_enc(
            batch["ctx_emb"], batch["ctx_num"], batch["ctx_num_mask"],
            batch["ctx_src"], batch["ctx_days"], batch["ctx_pad_mask"],
        )
        z_price = self.price_enc(batch["x_price"], batch["x_price_mask"], batch["prev_op_id"])

        cond = (
            self.trig_emb(batch["trig_id"].long().clamp(0, 5))
            + self.angle_proj(batch["angle_vec"])
            + self.broker_emb(batch["broker_id"].long().clamp(0, self.broker_emb.num_embeddings - 1))
            + self.induty_emb(batch["induty_id"].long().clamp(0, self.induty_emb.num_embeddings - 1))
        )
        cond = self.cond_mlp(cond)

        B = z_price.size(0)
        q = self.task_queries.expand(B, -1, -1)
        fin_w, ctx_w = None, None
        n_dec = len(self.layers)
        for i, layer in enumerate(self.layers):
            q, fin_w, ctx_w = layer(q, cond, m_ctx, ctx_mask, m_fin, fin_mask, return_pointers=(i == n_dec - 1))
        q = self.final_norm(q)

        # 1) Financial slot pointer distribution [B, 14, 21]
        ptr_21 = fin_w[:, :, :21]
        ptr_21 = ptr_21 / ptr_21.sum(dim=-1, keepdim=True).clamp(min=1e-6)

        # 2) External context sentence/table pointer distribution [B, 14, L] (excluding prepended empty_ctx_token at idx 0)
        ctx_real = ctx_w[:, :, 1:]
        ctx_sum = ctx_real.sum(dim=-1, keepdim=True)
        ctx_ptr = torch.where(ctx_sum > 1e-6, ctx_real / ctx_sum.clamp(min=1e-6), torch.zeros_like(ctx_real))

        q_tp = q[:, 0, :]
        gate = torch.sigmoid(self.tp_gate(torch.cat([q_tp, z_price], dim=-1)))
        h_tp = gate * q_tp + (1.0 - gate) * z_price
        logits_tp = self.tp_head(h_tp)

        q_nb = q[:, 1, :]
        logit_nb = self.nb_head(torch.cat([q_nb, z_price], dim=-1)).squeeze(-1)

        logits_sur = self.sur_head(q[:, 2, :])

        q_ev = q[:, 3:, :]
        logits_ev = (q_ev * self.ev_weight.unsqueeze(0)).sum(dim=-1) + self.ev_bias.unsqueeze(0)

        return {
            "logits_tp": logits_tp,
            "logit_nb": logit_nb,
            "logits_sur": logits_sur,
            "logits_ev": logits_ev,
            "ptr_21": ptr_21,
            "ptr_mean": ptr_21.mean(dim=1),
            "ctx_ptr": ctx_ptr,
            "ctx_ptr_mean": ctx_ptr.mean(dim=1),
        }
