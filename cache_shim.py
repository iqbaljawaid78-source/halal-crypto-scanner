try:
    import streamlit as _st
    _HAS_ST = True
except Exception:
    _st = None
    _HAS_ST = False


def cache_data(func=None, **kwargs):
    if _HAS_ST and hasattr(_st, "cache_data"):
        if func is not None:
            return _st.cache_data(func)
        return _st.cache_data(**kwargs)

    def _decorator(fn):
        return fn

    if func is not None:
        return func
    return _decorator
