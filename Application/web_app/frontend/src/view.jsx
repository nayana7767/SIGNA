import {
  Children,
  createContext,
  createElement,
  useContext,
  useLayoutEffect,
  useMemo,
  useReducer,
  useRef,
} from "react";
import { startSession } from "./session.jsx";

const ViewContext = createContext(null);

function reduce(view, action) {
  if (action.type === "session")
    return { ...view, session: { ...view.session, ...action.patch } };
  const previous = view.fields[action.id] || {};
  const field = { ...previous, ...action.patch };
  if ("text" in action.patch) delete field.content;
  if ("content" in action.patch) delete field.text;
  return { ...view, fields: { ...view.fields, [action.id]: field } };
}

export function SessionProvider({ children }) {
  const [view, dispatch] = useReducer(reduce, { fields: {}, session: {} });
  const current = useRef(view);
  const runtime = useMemo(() => {
    const nodes = new Map();
    const handlers = new Map();
    // Event sequences and async completions can read their preceding write before React commits.
    const commit = (action) => {
      current.current = reduce(current.current, action);
      dispatch(action);
    };
    const update = (id, patch) => commit({ type: "field", id, patch });
    const read = (id, key) => {
      const field = current.current.fields[id];
      if (field && key in field) return field[key];
      return nodes.get(id)?.[key === "text" ? "textContent" : key];
    };
    const on = (id, event, fn) => handlers.set(id + "/" + event, fn);
    const fire = (id, event, e) => handlers.get(id + "/" + event)?.(e);
    const flag = (id, name, enabled) =>
      update(id, {
        flags: { ...current.current.fields[id]?.flags, [name]: enabled },
      });
    const domain = () => current.current.session;
    const setDomain = (patch) => commit({ type: "session", patch });
    return { nodes, handlers, update, read, on, fire, flag, domain, setDomain };
  }, []);
  useLayoutEffect(() => {
    const change = (event) => {
      const { id, value, checked, type } = event.target;
      if (!runtime.nodes.has(id)) return;
      runtime.update(id, type === "checkbox" ? { checked } : { value });
      runtime.fire(id, "change", event);
    };
    document.addEventListener("change", change);
    const cleanup = startSession(runtime);
    return () => {
      document.removeEventListener("change", change);
      cleanup();
      runtime.handlers.clear();
    };
  }, [runtime]);
  return (
    <ViewContext.Provider value={{ view, runtime }}>
      {children}
    </ViewContext.Provider>
  );
}

export function View({
  as,
  field,
  initialValue,
  initialChecked,
  children,
  ...base
}) {
  const { view, runtime } = useContext(ViewContext);
  const id = field || base.id;
  const { text, tail, content, flags, ...patch } = view.fields[id] || {};
  const props = { ...base, ...patch };
  if (flags) {
    const classes = new Set((base.className || "").split(" ").filter(Boolean));
    for (const [name, enabled] of Object.entries(flags)) {
      if (enabled) classes.add(name);
      else classes.delete(name);
    }
    props.className = [...classes].join(" ");
  }
  const ref = useMemo(
    () => (node) => {
      if (node) runtime.nodes.set(id, node);
      else runtime.nodes.delete(id);
    },
    [runtime, id],
  );
  props.ref = ref;
  props.onClick = (e) => runtime.fire(id, "click", e);
  if (as === "select" || as === "input" || as === "textarea") {
    if (base.type === "checkbox")
      props.checked = patch.checked ?? initialChecked ?? false;
    else props.value = patch.value ?? initialValue ?? "";
    props.onChange = (e) =>
      runtime.update(
        id,
        base.type === "checkbox"
          ? { checked: e.target.checked }
          : { value: e.target.value },
      );
    props.onInput = (e) => {
      runtime.update(
        id,
        base.type === "checkbox"
          ? { checked: e.target.checked }
          : { value: e.target.value },
      );
      runtime.fire(id, "input", e);
    };
    if (as === "textarea") children = undefined;
  }
  if (as === "img") {
    props.onLoad = (e) => runtime.fire(id, "load", e);
    props.onError = (e) => runtime.fire(id, "error", e);
  }
  if (tail !== undefined) {
    const parts = Children.toArray(children);
    parts[parts.length - 1] = tail;
    children = parts;
  }
  if (content !== undefined) children = content;
  if (text !== undefined) children = text;
  return children === undefined
    ? createElement(as, props)
    : createElement(as, props, children);
}
