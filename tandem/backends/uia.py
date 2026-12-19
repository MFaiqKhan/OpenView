"""Microsoft UI Automation, the accessibility interface of Windows: only the parts OpenView uses.

The interfaces are written out here (names, numbers and order are fixed by Windows), so nothing has to be
generated on the user's computer. A method without arguments listed is never called; it only keeps the order."""
from __future__ import annotations

from ctypes import POINTER, c_double, c_int, c_uint
from ctypes.wintypes import BOOL, HWND, POINT, RECT

from comtypes import BSTR, COMMETHOD, GUID, HRESULT, IUnknown
from comtypes.automation import VARIANT
from comtypes.automation import _midlSAFEARRAY as SAFEARRAY


def _iface(name: str, iid: str):
    return type(name, (IUnknown,), {"_iid_": GUID("{" + iid + "}"), "_idlflags_": []})


def _m(name, *args, out=None):
    spec = [(["in"], t) for t in args]
    if out is not None:
        spec.append((["out", "retval"], POINTER(out)))
    return COMMETHOD([], HRESULT, name, *spec)


def _skip(*names):
    return [COMMETHOD([], HRESULT, n) for n in names]


Element = _iface("IUIAutomationElement", "d22108aa-8ac5-49a5-837b-37bbb3d7591e")
ElementArray = _iface("IUIAutomationElementArray", "14314595-b4bc-4055-95f2-58f2e42c9855")
Condition = _iface("IUIAutomationCondition", "352ffba8-0973-437c-a61f-f64cafd81df9")
TreeWalker = _iface("IUIAutomationTreeWalker", "4042c624-389c-4afc-a630-9df854a541fc")
CacheRequest = _iface("IUIAutomationCacheRequest", "b32a92b5-bc25-4078-9c08-d7ee95c48e03")
Automation = _iface("IUIAutomation", "30cbe57d-d9d0-452a-ab13-7ac5ac4825ee")
ValuePattern = _iface("IUIAutomationValuePattern", "a94cd8b1-0844-4cd6-9d2d-640537ab39e9")
TextRange = _iface("IUIAutomationTextRange", "a543cc6a-f4ae-494b-8239-c814481187a8")
TextRangeArray = _iface("IUIAutomationTextRangeArray", "ce4ae76a-e717-4c98-81ea-47371d028eb6")
TextPattern = _iface("IUIAutomationTextPattern", "32eba289-3583-42c9-9c59-3b6d9a1e9b6a")
SelectionItemPattern = _iface("IUIAutomationSelectionItemPattern", "a8efa66a-0fda-421a-9194-38021f3578ea")
ScrollItemPattern = _iface("IUIAutomationScrollItemPattern", "b488300f-d015-4f19-9c29-bb595e3645ef")
ExpandCollapsePattern = _iface("IUIAutomationExpandCollapsePattern", "619be086-1f4e-4ee4-bafa-210128738730")
TogglePattern = _iface("IUIAutomationTogglePattern", "94cf8058-9b8d-4ab9-8bfd-4cd0a33c8c70")
InvokePattern = _iface("IUIAutomationInvokePattern", "fb377fbe-8ea6-46d5-9c73-6499642d3059")
SelectionPattern = _iface("IUIAutomationSelectionPattern", "5ed5202e-b2ac-47a6-b638-4b0bf140d78e")

P = POINTER
Condition._methods_ = []
ElementArray._methods_ = [_m("Length", out=c_int), _m("GetElement", c_int, out=P(Element))]


def _props(prefix: str):
    s, b, i = BSTR, BOOL, c_int
    kinds = {"ProcessId": i, "ControlType": i, "LocalizedControlType": s, "Name": s, "AcceleratorKey": s, "AccessKey": s,
             "HasKeyboardFocus": b, "IsKeyboardFocusable": b, "IsEnabled": b, "AutomationId": s, "ClassName": s, "HelpText": s,
             "Culture": i, "IsControlElement": b, "IsContentElement": b, "IsPassword": b, "NativeWindowHandle": HWND, "ItemType": s,
             "IsOffscreen": b, "Orientation": i, "FrameworkId": s, "IsRequiredForForm": b, "ItemStatus": s, "BoundingRectangle": RECT,
             "LabeledBy": P(Element), "AriaRole": s, "AriaProperties": s, "IsDataValidForForm": b, "ControllerFor": P(ElementArray),
             "DescribedBy": P(ElementArray), "FlowsTo": P(ElementArray), "ProviderDescription": s}
    return [_m(prefix + n, out=t) for n, t in kinds.items()]


Element._methods_ = [
    _m("SetFocus"), _m("GetRuntimeId", out=SAFEARRAY(c_int)), _m("FindFirst", c_int, P(Condition), out=P(Element)),
    _m("FindAll", c_int, P(Condition), out=P(ElementArray)),
    _m("FindFirstBuildCache", c_int, P(Condition), P(CacheRequest), out=P(Element)),
    _m("FindAllBuildCache", c_int, P(Condition), P(CacheRequest), out=P(ElementArray)),
    _m("BuildUpdatedCache", P(CacheRequest), out=P(Element)),
    _m("GetCurrentPropertyValue", c_int, out=VARIANT), _m("GetCurrentPropertyValueEx", c_int, BOOL, out=VARIANT),
    _m("GetCachedPropertyValue", c_int, out=VARIANT), _m("GetCachedPropertyValueEx", c_int, BOOL, out=VARIANT),
    *_skip("GetCurrentPatternAs", "GetCachedPatternAs"),
    _m("GetCurrentPattern", c_int, out=P(IUnknown)), _m("GetCachedPattern", c_int, out=P(IUnknown)),
    _m("GetCachedParent", out=P(Element)), _m("GetCachedChildren", out=P(ElementArray)),
    *_props("Current"), *_props("Cached"), *_skip("GetClickablePoint")]
TreeWalker._methods_ = [
    *[_m(n, P(Element), out=P(Element)) for n in ("GetParentElement", "GetFirstChildElement", "GetLastChildElement", "GetNextSiblingElement",
                                                  "GetPreviousSiblingElement", "NormalizeElement")],
    *[_m(n + "BuildCache", P(Element), P(CacheRequest), out=P(Element)) for n in (
        "GetParentElement", "GetFirstChildElement", "GetLastChildElement", "GetNextSiblingElement", "GetPreviousSiblingElement", "NormalizeElement")],
    _m("Condition", out=P(Condition))]
CacheRequest._methods_ = [
    _m("AddProperty", c_int), _m("AddPattern", c_int), _m("Clone", out=P(CacheRequest)), _m("get_TreeScope", out=c_int), _m("put_TreeScope", c_int),
    _m("get_TreeFilter", out=P(Condition)), _m("put_TreeFilter", P(Condition)), _m("get_AutomationElementMode", out=c_int),
    _m("put_AutomationElementMode", c_int)]
Automation._methods_ = [
    *_skip("CompareElements", "CompareRuntimeIds"), _m("GetRootElement", out=P(Element)), _m("ElementFromHandle", HWND, out=P(Element)),
    _m("ElementFromPoint", POINT, out=P(Element)), _m("GetFocusedElement", out=P(Element)), _m("GetRootElementBuildCache", P(CacheRequest), out=P(Element)),
    _m("ElementFromHandleBuildCache", HWND, P(CacheRequest), out=P(Element)), _m("ElementFromPointBuildCache", POINT, P(CacheRequest), out=P(Element)),
    _m("GetFocusedElementBuildCache", P(CacheRequest), out=P(Element)), _m("CreateTreeWalker", P(Condition), out=P(TreeWalker)),
    _m("ControlViewWalker", out=P(TreeWalker)), _m("ContentViewWalker", out=P(TreeWalker)), _m("RawViewWalker", out=P(TreeWalker)),
    _m("RawViewCondition", out=P(Condition)), _m("ControlViewCondition", out=P(Condition)), _m("ContentViewCondition", out=P(Condition)),
    _m("CreateCacheRequest", out=P(CacheRequest)), _m("CreateTrueCondition", out=P(Condition)), _m("CreateFalseCondition", out=P(Condition)),
    _m("CreatePropertyCondition", c_int, VARIANT, out=P(Condition)),
    *_skip(*"""CreatePropertyConditionEx CreateAndCondition CreateAndConditionFromArray CreateAndConditionFromNativeArray
        CreateOrCondition CreateOrConditionFromArray CreateOrConditionFromNativeArray CreateNotCondition
        AddAutomationEventHandler RemoveAutomationEventHandler AddPropertyChangedEventHandlerNativeArray AddPropertyChangedEventHandler
        RemovePropertyChangedEventHandler AddStructureChangedEventHandler RemoveStructureChangedEventHandler AddFocusChangedEventHandler
        RemoveFocusChangedEventHandler RemoveAllEventHandlers IntNativeArrayToSafeArray IntSafeArrayToNativeArray
        RectToVariant VariantToRect SafeArrayToRectNativeArray CreateProxyFactoryEntry
        ProxyFactoryMapping GetPropertyProgrammaticName GetPatternProgrammaticName PollForPotentialSupportedPatterns
        PollForPotentialSupportedProperties CheckNotSupported ReservedNotSupportedValue ReservedMixedAttributeValue
        ElementFromIAccessible ElementFromIAccessibleBuildCache""".split())]


class Automation2(Automation):
    """Windows 8 and later: how long to wait for a program that does not answer."""
    _iid_ = GUID("{34723aff-0c9d-49d0-9896-7ab52df8cd8a}")
    _idlflags_ = []


Automation2._methods_ = [_m("get_AutoSetFocus", out=BOOL), _m("put_AutoSetFocus", BOOL), _m("get_ConnectionTimeout", out=c_uint),
                         _m("put_ConnectionTimeout", c_uint), _m("get_TransactionTimeout", out=c_uint), _m("put_TransactionTimeout", c_uint)]
ValuePattern._methods_ = [_m("SetValue", BSTR), _m("CurrentValue", out=BSTR), _m("CurrentIsReadOnly", out=BOOL)]
TextRangeArray._methods_ = [_m("Length", out=c_int), _m("GetElement", c_int, out=P(TextRange))]
TextRange._methods_ = [
    _m("Clone", out=P(TextRange)), _m("Compare", P(TextRange), out=BOOL), _m("CompareEndpoints", c_int, P(TextRange), c_int, out=c_int),
    _m("ExpandToEnclosingUnit", c_int), *_skip("FindAttribute"), _m("FindText", BSTR, BOOL, BOOL, out=P(TextRange)), *_skip("GetAttributeValue"),
    _m("GetBoundingRectangles", out=SAFEARRAY(c_double)), _m("GetEnclosingElement", out=P(Element)), _m("GetText", c_int, out=BSTR),
    _m("Move", c_int, c_int, out=c_int), _m("MoveEndpointByUnit", c_int, c_int, c_int, out=c_int),
    _m("MoveEndpointByRange", c_int, P(TextRange), c_int), _m("Select"), _m("AddToSelection"), _m("RemoveFromSelection"), _m("ScrollIntoView", BOOL),
    _m("GetChildren", out=P(ElementArray))]
TextPattern._methods_ = [*_skip("RangeFromPoint", "RangeFromChild"), _m("GetSelection", out=P(TextRangeArray)), _m("GetVisibleRanges", out=P(TextRangeArray)),
                         _m("DocumentRange", out=P(TextRange)), _m("SupportedTextSelection", out=c_int)]
SelectionItemPattern._methods_ = [_m("Select"), _m("AddToSelection"), _m("RemoveFromSelection"), _m("CurrentIsSelected", out=BOOL)]
ScrollItemPattern._methods_ = [_m("ScrollIntoView")]
ExpandCollapsePattern._methods_ = [_m("Expand"), _m("Collapse"), _m("CurrentExpandCollapseState", out=c_int)]
TogglePattern._methods_ = [_m("Toggle"), _m("CurrentToggleState", out=c_int)]
InvokePattern._methods_ = [_m("Invoke")]
SelectionPattern._methods_ = [_m("GetCurrentSelection", out=P(ElementArray))]

CLSID = GUID("{e22ad333-b25f-460c-83d0-0581107395c9}")   # CUIAutomation8
PATTERNS = {"invoke": (10000, InvokePattern), "selection": (10001, SelectionPattern), "value": (10002, ValuePattern),
            "expand": (10005, ExpandCollapsePattern), "select": (10010, SelectionItemPattern), "text": (10014, TextPattern),
            "toggle": (10015, TogglePattern), "scroll into view": (10017, ScrollItemPattern)}
# property numbers
RECTANGLE, PID, CONTROL_TYPE, NAME, FOCUSED, FOCUSABLE, ENABLED, AUTOMATION_ID, CLASS = 30001, 30002, 30003, 30005, 30008, 30009, 30010, 30011, 30012
PASSWORD, HANDLE, OFFSCREEN, FRAMEWORK, REQUIRED, VALUE, READ_ONLY, EXPANDED, SELECTED, TOGGLE, ARIA_ROLE, HEADING = \
    30019, 30020, 30022, 30024, 30025, 30045, 30046, 30070, 30079, 30086, 30101, 30173
CONTROL_TYPES = dict(enumerate((
    "Button Calendar CheckBox ComboBox Edit Hyperlink Image ListItem List Menu MenuBar MenuItem ProgressBar RadioButton ScrollBar Slider Spinner "
    "StatusBar Tab TabItem Text ToolBar ToolTip Tree TreeItem Custom Group Thumb DataGrid DataItem Document SplitButton Window Pane Header HeaderItem "
    "Table TitleBar Separator SemanticZoom AppBar").split(), 50000))


def create():
    import comtypes.client
    a = comtypes.client.CreateObject(CLSID, interface=Automation)
    try:   # a program that hangs must not freeze the agent (the default waits 20 s)
        b = a.QueryInterface(Automation2)
        b.put_ConnectionTimeout(1500)
        b.put_TransactionTimeout(4000)
    except Exception:  # noqa: BLE001  (Windows 7, or the older of the two automation classes)
        pass
    return a


def pattern(el, name: str):
    """This element's side of one kind of control (value, text, ...), or None if it has none."""
    number, iface = PATTERNS[name]
    try:
        p = el.GetCurrentPattern(number)
        return p.QueryInterface(iface) if p else None
    except Exception:  # noqa: BLE001  (the element is gone, or the app does not answer)
        return None
