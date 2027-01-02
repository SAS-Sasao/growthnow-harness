import functools,lxml.etree as E
def patch():
    import pptx.oxml.xmlchemy as X, pptx.oxml.ns as N, docx.oxml.xmlchemy as DX, docx.oxml.ns as DN
    import sys
    for mod,ns in ((X,N),(DX,DN)):
        q=functools.lru_cache(None)(ns.qn); old=ns.qn
        for m in list(sys.modules.values()):
            if getattr(m,'qn',None) is old: m.qn=q
        nm=mod._nsmap if hasattr(mod,'_nsmap') else mod.nsmap
        comp=functools.lru_cache(None)(lambda s,nm=nm:E.XPath(s,namespaces=nm))
        mod.BaseOxmlElement.xpath=lambda self,s,comp=comp:comp(s)(self)
