"""Download every model at image build time so the worker can run with no network access."""
from docling.datamodel.base_models import InputFormat

from app.extraction.runner import _converter

_converter(False).initialize_pipeline(InputFormat.PDF)
_converter.cache_clear()
_converter(True).initialize_pipeline(InputFormat.IMAGE)
