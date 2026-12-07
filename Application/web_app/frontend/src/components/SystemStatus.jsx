import { View } from "../view.jsx";

export default function SystemStatus() {
  return (
    <section className={"status-strip"} aria-label={"System status"}>
      <View as="div" className={"status-chip"} id={"cameraStatus"}>
        <i></i>
        <span>{"Camera"}</span><View as="span" className={"status-value"}>{"disconnected"}</View>
      </View>
      <View as="div" className={"status-chip compat-status"} id={"framesStatus"}>
        <i></i>
        {"Frames · 0 received / 0 decoded"}
      </View>
      <View as="div" className={"status-chip compat-status"} id={"handsStatus"}>
        <i></i>
        {"Hand landmarks · waiting"}
      </View>
      <View as="div" className={"status-chip compat-status"} id={"poseStatus"}>
        <i></i>
        {"Pose landmarks · waiting"}
      </View>
      <View as="div" className={"status-chip ok"} id={"modelStatus"}>
        <i></i>
        <span>{"Model"}</span><View as="span" className={"status-value"}>{"loaded"}</View>
      </View>
      <View as="div" className={"status-chip"} id={"micStatus"}>
        <i></i>
        <span>{"Microphone"}</span><View as="span" className={"status-value"}>{"idle"}</View>
      </View>
      <View as="div" className={"status-chip"} id={"outputStatus"}>
        <i></i>
        <span>{"Speaker"}</span><View as="span" className={"status-value"}>{"ready"}</View>
      </View>
    </section>
  );
}
