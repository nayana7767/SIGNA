import { createRoot } from "react-dom/client";
import { SessionProvider, View } from "./view.jsx";
import Shell from "./components/Shell.jsx";
import "./tokens.css";
import "./signa.css";

createRoot(document.body).render(
  <SessionProvider>
    <Shell />
    <View
      as="div"
      className="toast"
      id="toast"
      role="status"
      aria-live="polite"
    />
  </SessionProvider>,
);
