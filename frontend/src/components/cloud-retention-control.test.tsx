import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { expect, it, vi } from "vitest"
import { CloudRetentionControl } from "./cloud-retention-control"

it("offers soft and hard retention without uploading a voice", async () => {
  const onChange = vi.fn()
  const view = render(<CloudRetentionControl value="normal" disabled={false} permanentlyProtected={false} onChange={onChange} />)
  await userEvent.click(screen.getByRole("radio", { name: "Never Rotate" }))
  expect(onChange).toHaveBeenCalledWith("never")
  view.rerender(<CloudRetentionControl value="never" disabled={false} permanentlyProtected={false} onChange={onChange} />)
  expect(screen.getByRole("radio", { name: "Never Rotate" })).toBeChecked()
  expect(screen.getByText(/can block a new voice/)).toBeVisible()
})

it("explains why saved remixes stay protected", () => {
  render(<CloudRetentionControl value="normal" disabled={false} permanentlyProtected onChange={vi.fn()} />)
  expect(screen.getByText("Protected Remix")).toBeVisible()
  expect(screen.queryByRole("radio")).not.toBeInTheDocument()
})
