import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { StatusBadge } from "@/components/ui/status-badge";
import { Checkbox } from "@/components/ui/checkbox";
import { FormField } from "@/components/ui/form-field";
import { AlertMessage } from "@/components/feedback/alert-message";
import { FormErrorBox } from "@/components/feedback/error-state";

describe("Button", () => {
  it("shows a loading state and blocks interaction", () => {
    render(<Button loading>Save</Button>);
    const button = screen.getByRole("button", { name: "Save" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");
  });

  it("supports the standard variants", () => {
    render(
      <>
        <Button variant="outline">Outline</Button>
        <Button variant="destructive">Delete</Button>
        <Button variant="secondary">Secondary</Button>
        <Button variant="ghost">Ghost</Button>
        <Button variant="link">Link</Button>
      </>
    );
    expect(screen.getByRole("button", { name: "Outline" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Delete" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Link" })).toBeEnabled();
  });
});

describe("Badge and StatusBadge", () => {
  it("renders standard badge variants", () => {
    render(
      <>
        <Badge variant="neutral">Neutral</Badge>
        <Badge variant="informational">Info</Badge>
        <Badge variant="success">Success</Badge>
        <Badge variant="warning">Warning</Badge>
        <Badge variant="danger">Danger</Badge>
      </>
    );
    expect(screen.getByText("Neutral")).toBeInTheDocument();
    expect(screen.getByText("Info")).toBeInTheDocument();
  });

  it("renders a status dot unless disabled", () => {
    const { container } = render(
      <StatusBadge tone="warning">Running</StatusBadge>
    );
    expect(screen.getByText("Running")).toBeInTheDocument();
    expect(container.querySelectorAll("span[aria-hidden]").length).toBe(1);

    const { container: noDot } = render(
      <StatusBadge tone="warning" dot={false}>
        Running
      </StatusBadge>
    );
    expect(noDot.querySelectorAll("span[aria-hidden]").length).toBe(0);
  });
});

describe("AlertMessage", () => {
  it("uses alert semantics for errors only", () => {
    render(
      <>
        <AlertMessage tone="danger">Request failed</AlertMessage>
        <AlertMessage tone="info">Heads up</AlertMessage>
        <AlertMessage tone="success" role="status">
          Saved
        </AlertMessage>
      </>
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Request failed");
    expect(screen.getByRole("note")).toHaveTextContent("Heads up");
    expect(screen.getByRole("status")).toHaveTextContent("Saved");
  });
});

describe("Form primitives", () => {
  it("shows label, required marker and error in one position", () => {
    render(
      <FormField id="email" label="Email" required error="Email is required.">
        <input id="email" aria-invalid="true" aria-describedby="email-error" />
      </FormField>
    );
    expect(screen.getByLabelText(/Email/)).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("alert")).toHaveTextContent("Email is required.");
    expect(screen.getByRole("alert")).toHaveAttribute("id", "email-error");
  });

  it("shows helper text when there is no error", () => {
    render(
      <FormField id="name" label="Name" helper="Use your full name.">
        <input id="name" aria-describedby="name-helper" />
      </FormField>
    );
    expect(screen.getByText("Use your full name.")).toHaveAttribute(
      "id",
      "name-helper"
    );
  });

  it("renders a form-level error box", () => {
    render(<FormErrorBox>Could not save.</FormErrorBox>);
    expect(screen.getByRole("alert")).toHaveTextContent("Could not save.");
  });

  it("renders an accessible checkbox", () => {
    render(
      <label>
        <Checkbox defaultChecked disabled />
        Acknowledge
      </label>
    );
    const checkbox = screen.getByRole("checkbox", { name: "Acknowledge" });
    expect(checkbox).toBeChecked();
    expect(checkbox).toBeDisabled();
  });
});
