import { View } from "../view.jsx";
import AgePanel from "./AgePanel.jsx";
import CameraPanel from "./CameraPanel.jsx";
import RecognitionPanel from "./RecognitionPanel.jsx";
import ReviewPanel from "./ReviewPanel.jsx";

export default function SignPage() {
  return (
    <View as="section" className={"page-panel active"} id={"signPage"}>
      <div className={"layout"}>
        <CameraPanel />
        <aside className={"right-col"}>
          <AgePanel />
          <RecognitionPanel />
          <ReviewPanel />
        </aside>
      </div>
    </View>
  );
}
