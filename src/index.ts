import { Plugin } from "@opencode/plugin"
import { startPlugin } from "./manager.js"

export default Plugin.define({
  id: "45degree.opencode-plugins",
  async setup(ctx) {
    return startPlugin(ctx)
  },
})
