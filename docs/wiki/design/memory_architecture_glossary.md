<!-- Source: docs/wiki/design/memory_architecture_glossary.md -->

# Memory Architecture & Lifecycle Domain Glossary

This document captures the **Ubiquitous Language** and **Domain Models** governing memory management, resource lifecycles, and platform interoperability in ATBCmder (Python 3.12+ / PySide6 / macOS).

---

## 1. Core Memory Concepts & OS Primitives

### Resident Set Size (RSS)
The portion of process memory held in physical RAM. Unlike Virtual Memory Size (VSS) or Address Space, RSS directly affects macOS system memory pressure and is measured by tools like Activity Monitor or `psutil.Process().memory_info().rss`.

### Magazine Allocator (Darwin `libsystem_malloc`)
The default user-space C memory allocator in macOS (Darwin). It divides heap memory into magazines (thread caches) and size classes (nano, tiny, small, large). When Python releases objects, `libsystem_malloc` retains memory pages inside its magazine freelists rather than returning them to the kernel.

### Memory Compactor (`malloc_zone_pressure_relief`)
A native Darwin C API (`malloc_zone_pressure_relief(malloc_zone_t* zone, size_t goal)`) that instructs the macOS magazine allocator to inspect free page runs across all zones and issue `madvise(..., MADV_FREE_REUSABLE)` to the Darwin kernel, releasing physical RAM pages without invalidating address ranges.

### Cocoa Autorelease Pool (`objc.autorelease_pool`)
In Apple Foundation / Cocoa, Objective-C methods returning non-owned objects register them in the current thread's autorelease pool. In PyObjC applications, background threads or batch loops without an explicit `with objc.autorelease_pool():` retain `NSURL` and `NSString` bridge allocations until process exit.

---

## 2. Qt Graphical Resource Domain Model

```
+------------------------------------+          +------------------------------------+
|       Background Worker Space      |          |           GUI Thread Space         |
|         (Thread-Safe CPU)          |          |        (Window Server / GPU)       |
+------------------------------------+          +------------------------------------+
| - File decoding (Pillow / libpng)  |          | - QGraphicsScene / QGraphicsItem   |
| - Pixel manipulation & scaling     |          | - UI Widgets & QLabel display      |
| - Thread-safe QImage instances     |          | - Cocoa NSView / CALayer backing   |
+------------------------------------+          +------------------------------------+
                  |                                               ^
                  |  Qt QueuedConnection (Signal[str, QImage])    |
                  +-----------------------------------------------+
                                          |
                                          v
                            Just-In-Time QPixmap Conversion
                            (QPixmap.fromImage(qimage))
```

### `QImage` (Off-Screen Pixel Buffer)
A hardware-independent image representation designed for direct I/O and pixel manipulation. It exists purely in user memory and is **100% thread-safe**. All background workers (such as `ThumbnailManager`) must exclusively create, scale, and pass `QImage` instances.

### `QPixmap` (Display Server Texture)
An off-screen image representation designed and optimized for displaying images on screen. On macOS, `QPixmap` allocates and binds backing store textures directly with the WindowServer / CoreGraphics display engine. **It is strictly prohibited to create or manipulate `QPixmap` outside the Qt GUI thread**.

### Bounded LRU Cache (Least Recently Used)
An in-memory store (`OrderedDict` or capped `dict`) enforcing a fixed maximum entry count (e.g. `DEFAULT_MEMORY_CACHE_SIZE = 150` for thumbnails, `256` for vector symbols, `200` for system icons). When capacity is reached, the oldest unused item is popped, preventing monotonic memory growth.

---

## 3. Component Lifecycle & Lazy Loading Models

### Lazy Proxy (`_make_lazy_dialog`)
A structural proxy pattern combining a metaclass (`_LazyMeta`) and class wrapper (`_LazyProxy`) to defer importing heavy dialog dependencies until the user triggers the action. It handles:
- Lazy instantiation via `__new__`
- Type checking compatibility via `__instancecheck__` and `__subclasscheck__`
- Seamless transparent patching in unit test harnesses

### PEP 562 Lazy Module Exports
Python's module-level `__getattr__` and `__dir__` protocol introduced in Python 3.7. In package `atbcmder.ui.universal_viewer`, module attributes are resolved on demand via `_LAZY_EXPORTS`, eliminating the need to import all 14 panel subclasses at application startup.

### `WA_DeleteOnClose` (`Qt.WidgetAttribute.WA_DeleteOnClose`)
A Qt widget attribute instructing the Qt object tree to automatically invoke `deleteLater()` on the C++ QWidget whenever `close()` is accepted. By default, Qt top-level windows merely hide (`hide()`), preserving their full memory footprint unless `WA_DeleteOnClose` is explicitly enabled.

### Buffer Unbinding & Signal Hygiene
The practice of detaching signals (`blockSignals(True)`) and clearing document buffers (such as `QTextDocument` or `QPlainTextDocument`) immediately upon window closure to ensure large text files (e.g. 10MB–50MB logs) and syntax highlighters do not linger in memory while waiting for garbage collection.
