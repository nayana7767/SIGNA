import { View } from "../view.jsx";
import CameraPanel from "./CameraPanel.jsx";
import RecognitionPanel from "./RecognitionPanel.jsx";
import ReviewPanel from "./ReviewPanel.jsx";

export default function SignPage() {
  return (
    <View as="section" className={"page-panel active"} id={"signPage"}>
      <div className={"layout"}>
        <CameraPanel />
        <aside className={"right-col"}>
          <RecognitionPanel />
          <ReviewPanel />
        </aside>
      </div>
    </View>
  );
}
