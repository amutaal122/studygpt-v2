"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Chat } from "@/components/Chat";

export default function Home() {
  const pathname = usePathname();
  const [chat, setChat] = useState(0);
  const started = useRef(false);

  // A first answer moves the address to /c/<id> but leaves this page (and its Chat) in place, and Next keeps
  // recent pages alive. So being back on "/" with a conversation already started means "New chat".
  useEffect(() => {
    if (pathname !== "/" || !started.current) return;
    started.current = false;
    setChat((n) => n + 1);
  }, [pathname]);

  return <Chat key={chat} onStarted={() => { started.current = true; }} />;
}
