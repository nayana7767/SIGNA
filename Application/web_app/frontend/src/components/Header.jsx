import { View } from "../view.jsx";

export default function Header() {
  return (
    <header className={"topbar"}>
      <div className={"brand"}>
        <div className={"mark"} aria-hidden={"true"}>
          {"S"}
        </div>
        <span>{"SIGNA"}</span>
      </div>
      <label className={"theme-picker"} htmlFor={"themeSelect"}>
        {"Theme "}
        <View
          as="select"
          id={"themeSelect"}
          aria-label={"Choose app theme"}
          initialValue={"aurora"}
        >
          <option value={"aurora"}>{"Light"}</option>
          <option value={"calm"} hidden>{"Light (legacy alias)"}</option>
          <option value={"dark"}>{"Dark"}</option>
          <option value={"high-contrast"}>{"High contrast"}</option>
          <option value={"colorful"} hidden>{"Colorful (legacy alias)"}</option>
        </View>
      </label>
    </header>
  );
}
