import { View } from "../view.jsx";

export default function Footer() {
  return (
    <footer className={"footer"}>
      <View as="span" id={"modelEvaluation"}>
        {"Model evaluation loads from its report."}
      </View>
      <span>
        {"Isolated clips only; live-stream accuracy remains unmeasured"}
      </span>
    </footer>
  );
}
