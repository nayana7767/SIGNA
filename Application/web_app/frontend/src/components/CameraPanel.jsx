import { View } from "../view.jsx";
import Diagnostics from "./Diagnostics.jsx";

export default function CameraPanel() {
  return (
    <section className={"card camera-card"}>
      <div className={"card-head"}>
        <div>
          <h2>{"Camera & signing area"}</h2>
          <p className={"sub"}>
            {"Keep your face, shoulders, and hands visible in the frame."}
          </p>
        </div>
        <View as="div" className={"live-pill"} id={"livePill"}>
          <i className={"dot"}></i>
          <View as="span" id={"liveText"}>
            {"Camera off"}
          </View>
        </View>
      </div>
      <div className={"select-wrap camera-source-picker"}>
        <label htmlFor={"cameraSource"}>{"Camera source"}</label>
        <View as="select" id={"cameraSource"} initialValue={"webcam"}>
          <option value={"webcam"}>{"Laptop webcam (this computer)"}</option>
          <option value={"mjpeg"}>{"Wi-Fi camera stream"}</option>
        </View>
      </div>
      <View as="div" id={"wifiCameraControls"} hidden>
        <div className={"stream-row"}>
          <div className={"stream-field"}>
            <label htmlFor={"streamUrl"}>
              {"Wi-Fi camera live-stream URL"}
            </label>
            <View
              as="input"
              id={"streamUrl"}
              type={"url"}
              initialValue={"http://192.168.18.133/stream"}
              spellCheck={"false"}
              placeholder={"http://camera-ip/stream"}
            />
          </div>
        </div>
        <div className={"camera-address-tools"}>
          <View
            as="a"
            className={"stream-link"}
            id={"cameraStatusLink"}
            href={"http://192.168.18.133/status"}
            target={"_blank"}
            rel={"noreferrer"}
          >
            {"Camera status ↗"}
          </View>
          <span className={"camera-address-help"}>
            {"Use this mode for an MJPEG Wi-Fi stream."}
          </span>
        </div>
      </View>
      <div className={"camera-address-tools"}>
        <View
          as="button"
          className={"btn secondary"}
          id={"saveCameraBtn"}
          type={"button"}
        >
          {"Save & connect"}
        </View>
        <View
          as="button"
          className={"btn ghost"}
          id={"testCameraBtn"}
          type={"button"}
        >
          {"Test connection"}
        </View>
        <View
          as="span"
          className={"camera-address-status"}
          id={"cameraAddressStatus"}
          aria-live={"polite"}
        >
          {"Laptop webcam selected"}
        </View>
      </div>
      <View as="div" className={"preview"} id={"preview"}>
        <View as="img" id={"networkStream"} alt={"Live camera stream"} />
        <div className={"placeholder"}>
          <div className={"camera-icon"}>{"◉"}</div>
          <strong>{"Your camera preview appears here"}</strong>
          <span>{"Connect to the camera stream when you are ready."}</span>
        </div>
        <div className={"cam-status"}>
          <i className={"dot"}></i>{" "}
          <View as="span" id={"camStatusLabel"}>
            {"Live stream"}
          </View>
        </div>
      </View>
      <div className={"under-preview"}>
        <View as="span" className={"small-note"} id={"cameraNote"}>
          {
            "Stream is displayed in the browser and is not saved by this prototype."
          }
        </View>
        <View as="button" className={"btn primary"} id={"cameraBtn"}>
          {"Connect camera"}
        </View>
      </div>
      <Diagnostics />
      <div className={"notice"}>
        <strong>{"Live model:"}</strong>{" "}
        <View as="span" id={"modelNoticeText"}>
          {
            "This page uses the Phase 2 pilot through a local Python service. Laptop webcam frames stay in memory and are discarded; no video file is created."
          }
        </View>
      </div>
    </section>
  );
}
