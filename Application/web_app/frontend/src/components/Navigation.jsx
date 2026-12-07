import { View } from "../view.jsx";

export default function Navigation() {
  return (
    <nav className={"app-tabs"} aria-label={"Communication direction"}>
      <View
        as="button"
        field="tab-signPage"
        className={"app-tab active"}
        data-page={"signPage"}
      >
        {"Communicate"}
      </View>
      <View
        as="button"
        field="tab-speechPage"
        className={"app-tab"}
        data-page={"speechPage"}
      >
        {"Speech to text"}
      </View>
      <View
        as="button"
        field="tab-testPage"
        className={"app-tab"}
        data-page={"testPage"}
      >
        {"Settings"}
      </View>
    </nav>
  );
}
