import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // `next dev` serves its assets only to the host it was started with, which is
  // `localhost`. Any other name for this machine is a different origin to it, so
  // the page loads but every `/_next/static` chunk 403s and the HMR socket is
  // refused -- an unstyled, inert page rather than an error that says why.
  //
  // `127.0.0.1` is the same machine under its address. The wildcard is the LAN,
  // for opening the table on a phone or a player's laptop: `next dev` advertises
  // whatever private address the router handed out, and that changes with the
  // lease, so pinning today's number just moves the 403 to next week. Matching
  // is per dot-segment (see `isCsrfOriginAllowed`), so `*` stands in for one
  // octet. Narrow it to your own subnet if this machine ever shares a network
  // you do not trust.
  allowedDevOrigins: ["127.0.0.1", "192.168.*.*"],
};

export default nextConfig;
