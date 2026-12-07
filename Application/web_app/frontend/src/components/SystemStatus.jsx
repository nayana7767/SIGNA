import { View } from "../view.jsx";

export default function SystemStatus() {
  return (
    <section className={"status-strip"} aria-label={"System status"}>
      <View as="div" className={"status-chip"} id={"cameraStatus"}>
        <i></i>
        {"Camera · disconnected"}
      </View>
      <View as="div" className={"status-chip"} id={"framesStatus"}>
        <i></i>
        {"Frames · 0 received / 0 decoded"}
      </View>
      <View as="div" className={"status-chip"} id={"handsStatus"}>
        <i></i>
        {"Hand landmarks · waiting"}
      </View>
      <View as="div" className={"status-chip"} id={"poseStatus"}>
        <i></i>
        {"Pose landmarks · waiting"}
      </View>
      <View as="div" className={"status-chip ok"} id={"modelStatus"}>
        <i></i>
        {"Model · loaded"}
      </View>
      <View as="div" className={"status-chip"} id={"micStatus"}>
        <i></i>
        {"Microphone · idle"}
      </View>
      <View as="div" className={"status-chip"} id={"outputStatus"}>
        <i></i>
        {"Output · browser available"}
      </View>
    </section>
  );
}
