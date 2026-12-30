"""
AI Vulnerability Fix Module
"""
__all__ = ['router']


def __getattr__(name):
    # Keep the offline test CLI independent of FastAPI and provider setup.
    if name == "router":
        from .routes import router
        return router
    raise AttributeError(name)
