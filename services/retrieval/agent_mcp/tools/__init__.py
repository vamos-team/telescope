from agent_mcp.tools.charts import build_chart
from agent_mcp.tools.doc_table_search import search_document_tables
from agent_mcp.tools.doc_tables import get_document_table
from agent_mcp.tools.documents import search_documents
from agent_mcp.tools.filings import get_filing_table
from agent_mcp.tools.financials import query_financials
from agent_mcp.tools.news import search_news
from agent_mcp.tools.uploads import read_uploaded_document

TOOLS = (
    get_filing_table,
    query_financials,
    search_documents,
    get_document_table,
    read_uploaded_document,
    build_chart,
    search_news,
    search_document_tables,
)
