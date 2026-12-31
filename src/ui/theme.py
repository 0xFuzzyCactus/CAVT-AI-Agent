"""Executive CAVT bilingual theme with true RTL/LTR CSS logical styling."""

from __future__ import annotations

from src.ui.i18n import UiLanguage, direction_for


def build_theme_css(lang: UiLanguage) -> str:
    """Return scoped CSS supporting crisp RTL/LTR symmetry and institutional badges."""
    direction = direction_for(lang)
    align = "right" if direction == "rtl" else "left"
    border_edge = "border-right" if direction == "rtl" else "border-left"

    return f"""
<style>
  @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&family=Inter:wght@400;500;600;700&display=swap');

  .stApp {{
    font-family: 'IBM Plex Sans Arabic', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  }}

  .cavt-shell {{
    direction: {direction};
    text-align: {align};
  }}

  .cavt-hero {{
    direction: {direction};
    text-align: {align};
    background: linear-gradient(135deg, #0F2744 0%, #163A5F 65%, #0E5A54 100%);
    color: #F8FAFC;
    padding: 1.4rem 1.6rem;
    border-radius: 14px;
    margin-bottom: 1.1rem;
    border: 1px solid rgba(255, 255, 255, 0.12);
    box-shadow: 0 8px 24px rgba(15, 39, 68, 0.12);
  }}

  .cavt-eyebrow {{
    font-size: 0.74rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: #93C5FD;
    font-weight: 600;
    margin-bottom: 0.35rem;
  }}

  .cavt-hero h1 {{
    margin: 0 0 0.4rem 0;
    font-size: 1.65rem;
    font-weight: 700;
    color: #FFFFFF;
  }}

  .cavt-hero p {{
    margin: 0;
    font-size: 0.95rem;
    color: #E2E8F0;
    line-height: 1.6;
  }}

  .cavt-card {{
    direction: {direction};
    text-align: {align};
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 1.15rem 1.25rem;
    margin-bottom: 0.9rem;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
    color: #0F172A;
  }}

  .cavt-answer-body {{
    font-size: 1.02rem;
    line-height: 1.8;
    color: #0F172A;
    white-space: pre-wrap;
  }}

  .cavt-meta-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    align-items: center;
    margin-top: 0.85rem;
    padding-top: 0.75rem;
    border-top: 1px solid #F1F5F9;
    font-size: 0.82rem;
    color: #475569;
  }}

  .cavt-pill {{
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.18rem 0.65rem;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 600;
    line-height: 1.4;
  }}

  .cavt-pill-approved {{
    background: #DCFCE7;
    color: #166534;
    border: 1px solid #BBF7D0;
  }}

  .cavt-pill-draft {{
    background: #FEF3C7;
    color: #92400E;
    border: 1px solid #FDE68A;
  }}

  .cavt-pill-superseded {{
    background: #F1F5F9;
    color: #475569;
    border: 1px solid #CBD5E1;
  }}

  .cavt-pill-unknown {{
    background: #E0E7FF;
    color: #3730A3;
    border: 1px solid #C7D2FE;
  }}

  .cavt-pill-source {{
    background: #EFF6FF;
    color: #1E40AF;
    border: 1px solid #BFDBFE;
  }}

  .cavt-pill-latency {{
    background: #F0FDF4;
    color: #0E7C66;
    border: 1px solid #A7F3D0;
  }}

  .cavt-pill-preview {{
    background: #FFF7ED;
    color: #9A3412;
    border: 1px solid #FED7AA;
  }}

  .cavt-pill-reject {{
    background: #FEE2E2;
    color: #991B1B;
    border: 1px solid #FECACA;
  }}

  .cavt-pill-override {{
    background: #FEF3C7;
    color: #92400E;
    border: 1px solid #FDE68A;
  }}

  .cavt-pill-safe {{
    background: #ECFEFF;
    color: #155E75;
    border: 1px solid #A5F3FC;
  }}

  .cavt-citation {{
    direction: {direction};
    text-align: {align};
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    {border_edge}: 4px solid #0E7C66;
    border-radius: 10px;
    padding: 0.85rem 1rem;
    margin-bottom: 0.7rem;
  }}

  .cavt-filing-card {{
    direction: {direction};
    text-align: {align};
    background: #F8FAFC;
    border: 1px solid #CBD5E1;
    {border_edge}: 4px solid #0F2744;
    border-radius: 12px;
    padding: 1rem 1.2rem;
    margin-bottom: 0.9rem;
    color: #0F172A;
  }}

  .cavt-audit-card {{
    direction: {direction};
    text-align: {align};
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    {border_edge}: 4px solid #0E7C66;
    border-radius: 10px;
    padding: 0.9rem 1.1rem;
    margin-bottom: 0.75rem;
    color: #0F172A;
  }}

  .cavt-citation-header {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 0.4rem;
    margin-bottom: 0.45rem;
  }}

  .cavt-citation-grid {{
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.35rem 0.75rem;
    font-size: 0.84rem;
    color: #334155;
  }}

  .cavt-warning {{
    direction: {direction};
    text-align: {align};
    background: #FFFBEB;
    border: 1px solid #FCD34D;
    {border_edge}: 4px solid #D97706;
    border-radius: 10px;
    padding: 0.8rem 1rem;
    margin-bottom: 0.8rem;
    color: #78350F;
    font-size: 0.9rem;
  }}

  .cavt-footer {{
    direction: {direction};
    text-align: {align};
    font-size: 0.8rem;
    color: #64748B;
    padding-top: 0.6rem;
    border-top: 1px solid #E2E8F0;
    margin-top: 1rem;
  }}
</style>
""".strip()
