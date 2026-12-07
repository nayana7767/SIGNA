import { View } from "../view.jsx";

export default function Diagnostics() {
  return (
    <section
      className={"diagnostic-panel"}
      aria-live={"polite"}
      aria-label={"Live camera and landmark diagnostics"}
    >
      <div className={"diagnostic-head"}>
        <strong>{"Live camera diagnostics"}</strong>
        <span>
          {"Preview overlay · landmarks are drawn only when detected"}
        </span>
      </div>
      <div className={"diagnostic-grid"}>
        <div className={"diag-cell"}>
          <b>{"Camera"}</b>
          <View as="span" className={"diag-status"} id={"diagCamera"}>
            {"Disconnected"}
          </View>
        </div>
        <div className={"diag-cell"}>
          <b>{"Frames"}</b>
          <View as="span" id={"diagFrames"}>
            {"0 received · 0 decoded"}
          </View>
        </div>
        <div className={"diag-cell"}>
          <b>{"Landmarks"}</b>
          <View as="span" id={"diagLandmarks"}>
            {"0 hand frames · 0 pose detections"}
          </View>
        </div>
        <div className={"diag-cell"}>
          <b>{"Model"}</b>
          <View as="span" className={"diag-status ok"} id={"diagModel"}>
            {"Active ISL model loaded"}
          </View>
        </div>
        <div className={"diag-cell diag-wide"}>
          <b>{"Latest frame → MediaPipe input"}</b>
          <View as="span" id={"diagInput"}>
            {"Waiting for camera"}
          </View>
        </div>
        <div className={"diag-cell diag-wide"}>
          <b>{"Task configuration"}</b>
          <View as="span" id={"diagTasks"}>
            {"Not started"}
          </View>
        </div>
        <div className={"diag-cell diag-wide"}>
          <b>{"Landmark errors"}</b>
          <View as="span" id={"diagErrors"}>
            {"0 errors"}
          </View>
        </div>
        <div className={"diag-cell diag-wide"}>
          <b>{"Frame orientation"}</b>
          <View as="span" id={"diagOrientation"}>
            {"Raw camera orientation; no mirroring or rotation applied."}
          </View>
        </div>
        <div className={"diag-cell diag-wide"}>
          <b>{"Measured timing"}</b>
          <View as="span" id={"diagPerformance"}>
            {"Waiting for a live camera session."}
          </View>
        </div>
      </div>
    </section>
  );
}
