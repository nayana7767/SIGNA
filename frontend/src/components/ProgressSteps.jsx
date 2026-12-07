import { View } from "../view.jsx";

export default function ProgressSteps() {
  return (
    <nav className={"steps steps-legacy"} aria-label={"Conversation steps"}>
      <View as="div" field="step-1" className={"step active"} data-step={"1"}>
        <span className={"num"}>{"1"}</span>
        {"Audience setup"}
      </View>
      <View as="div" field="step-2" className={"step"} data-step={"2"}>
        <span className={"num"}>{"2"}</span>
        {"Live signs"}
      </View>
      <View as="div" field="step-3" className={"step"} data-step={"3"}>
        <span className={"num"}>{"3"}</span>
        {"Review sentence"}
      </View>
      <View as="div" field="step-4" className={"step"} data-step={"4"}>
        <span className={"num"}>{"4"}</span>
        {"Share message"}
      </View>
    </nav>
  );
}
