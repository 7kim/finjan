// What the iPhone web app shows for each answer from the hub (#30).
//
// Plain functions with no page, so `node --test` can check them.

export const CODE_DIGITS = 6;

/** The digits of what was typed, without spaces or anything else. */
export function cleanCode(typed) {
  return String(typed ?? "").replace(/[^0-9]/g, "");
}

/** True once a whole code has been typed. */
export function codeIsComplete(code) {
  return new RegExp(`^[0-9]{${CODE_DIGITS}}$`).test(code);
}

/** What the app shows when the hub couldn't be reached at all. */
export function unreachableView() {
  return {
    title: "Can't reach Finjan",
    message:
      "Check that Tailscale is on on this phone and that the Pi is plugged in, then try again.",
  };
}

/** What the app shows for an error answer it has no special screen for. */
export function problemView(status, body) {
  const error = body?.error;
  if (error?.code === "not_over_tailscale") {
    return { title: "Turn on Tailscale", message: error.message };
  }
  return {
    title: "Something went wrong",
    message: error?.message ?? `Finjan answered ${status}. Try again.`,
  };
}

/** The line under the greeting about the machine. */
export function machineLine(machine) {
  if (!machine) return "Finjan couldn't read the machine just now.";
  if (!machine.connected) return "The machine isn't connected right now.";
  if (machine.busy) return "The machine is busy brewing.";
  return "The machine is ready.";
}

/** The note about this phone, with the day it signed in. */
export function phoneNote(thisPhone) {
  const day = new Date(thisPhone.phone.signed_in_at).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
  return `This is ${thisPhone.profile.name}'s phone, signed in on ${day}.`;
}
