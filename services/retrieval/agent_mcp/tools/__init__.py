from agent_mcp.tools.charts import build_chart
from agent_mcp.tools.doc_table_search import search_document_tables
from agent_mcp.tools.doc_tables import get_document_table
from agent_mcp.tools.document_units import find_in_document, get_document_unit, list_document_units
from agent_mcp.tools.documents import search_documents, search_documents_batch
from agent_mcp.tools.filing_search import list_note_tables, search_filing_tables
from agent_mcp.tools.filings import get_filing_table
from agent_mcp.tools.financials import query_financials
from agent_mcp.tools.news import get_news_articles, search_news
from agent_mcp.tools.news_live import search_news_live
from agent_mcp.tools.prices import get_price_history
from agent_mcp.tools.uploads import read_uploaded_document

TOOLS = (
    get_filing_table,
    query_financials,
    search_documents,
    search_documents_batch,
    get_document_table,
    read_uploaded_document,
    build_chart,
    search_news,
    get_news_articles,
    search_news_live,
    get_price_history,
    search_document_tables,
    search_filing_tables,
    list_note_tables,
    list_document_units,
    get_document_unit,
    find_in_document,
)
