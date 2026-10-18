<!-- Source: docs/wiki/design/memory_architecture_glossary.md -->

# Memory Architecture & Lifecycle Domain Glossary

This document captures the **Ubiquitous Language** and **Domain Models** governing memory management, resource lifecycles, and platform interoperability in ATBCmder (Python 3.12+ / PySide6 / macOS).

Reviewed 2026-10-18 against current code and Qt documentation. For measurements, remaining defects and implementation tasks, use the [runtime memory and startup plan](2026-10-17-runtime-memory-optimization-plan.md).

---

## 1. Core Memory Concepts & OS Primitives

### Resident Set Size (RSS)
The process resident-set metric reported by tools such as `ps` or `psutil.Process().memory_info().rss`. It is not interchangeable with virtual address space, `vmmap TOTAL RESIDENT`, or macOS Physical footprint. Record the exact tool, column, units and workload; do not label Activity Monitor's general Memory column as RSS without verifying its meaning.

### Physical Footprint / Native Allocations
Use macOS footprint and native allocation timelines alongside RSS when comparing workloads. Python `tracemalloc` alone cannot account for all Qt, image-decoder and graphics allocations. A high value or delayed RSS reduction is not by itself proof of a leak; establish ownership, repeated-workload growth and post-close behavior.

### Magazine Allocator (Darwin `libsystem_malloc`)
The default user-space C memory allocator in macOS (Darwin). It divides heap memory into magazines (thread caches) and size classes (nano, tiny, small, large). When Python releases objects, `libsystem_malloc` retains memory pages inside its magazine freelists rather than returning them to the kernel.

### Memory Compactor (`malloc_zone_pressure_relief`)
A native Darwin allocator API that attempts to relieve pressure using already-free allocator memory and returns a byte count. It cannot release live Python/Qt objects and does not guarantee an immediate or equal RSS/footprint reduction. The current wrapper calls `gc.collect()` first; it does not clear icon caches. Treat it as a reclamation aid, not a leak fix.

### Reclamation Coordinator / 回收协调器
The 2026-10-19 first source batch uses one QApplication-owned scheduler to coalesce accepted-close hints and perform optional collection at interaction-idle points, with cooldown/backoff and bounded scalar reports. It does not own or destroy business resources, evict caches, or receive native system-pressure events. GC object counts, allocator-returned bytes and RSS samples remain distinct; none is a direct measurement of footprint saved. See the [implementation record](2026-10-19-automatic-memory-reclamation-batch.md).

### Cocoa Autorelease Pool (`objc.autorelease_pool`)
Autoreleased temporary objects are released when their enclosing pool drains. AppKit normally maintains a pool per main event-loop iteration; long loops or worker threads may need a local `with objc.autorelease_pool():` to bound temporary allocations. Missing a local pool does **not** imply every object survives until process exit. Releasing a pool also does not release objects retained by other owners. See [Apple's pool lifecycle guidance](https://developer.apple.com/library/archive/documentation/Cocoa/Conceptual/MemoryMgmt/Articles/mmAutoreleasePools.html).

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
A hardware-independent image representation for I/O and pixel manipulation. Qt documents it as **reentrant**, not universally thread-safe: workers may operate on independent instances; concurrent mutation of the same instance is not safe without synchronization. Publish completed images with clear ownership and no producer-side mutation after handoff. `QImage.sizeInBytes()` measures its pixel storage, not all native/GPU overhead. See [Qt QImage](https://doc.qt.io/qt-6/qimage.html).

### `QPixmap` (Display-Oriented Image)
An image representation optimized for screen display; backing storage is platform-dependent, not necessarily a dedicated WindowServer/GPU texture per pixmap. ATBCmder keeps creation, conversion and use on the GUI thread as its portability invariant. It has no `sizeInBytes()` API: record the source QImage pixel cost or an explicitly approximate physical-pixel estimate, and validate with native tools. Implicit sharing means multiple Python/Qt wrappers do not necessarily imply multiple pixel buffers.

### Bounded LRU Cache (Least Recently Used)
An in-memory store with an explicit eviction policy and entry/byte budget. An entry-count bound alone does not bound variable-sized images, queued results, or references retained by Qt icons/items. Removal from the cache only releases that owner's reference; verify all holders and include in-flight/GUI-pending results in total resource budgeting.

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
A Qt widget attribute requesting deletion of the widget when its close is accepted. Without it, accepting close normally hides a widget rather than destroying it; explicit cleanup or another owner may still release resources. Do not assume the flag is enabled on every viewer: check each caller and `closeEvent` path. Deferred deletion also requires the appropriate event-loop processing.

### Buffer Unbinding & Signal Hygiene
Explicitly stop producers, invalidate request generations, clear unnecessary buffers, detach known connections where appropriate, and release owned objects after work finishes. `blockSignals(True)` suppresses emissions from that object; it does not disconnect slots or cancel incoming queued events. Even disconnecting a queued connection can leave previously posted calls to be delivered, so generation checks must precede **all** state changes. See [Qt QObject disconnect](https://doc.qt.io/qt-6/qobject.html#disconnect).

### QObject Parent Ownership and View Model Replacement
Dropping a Python reference does not destroy an object still owned by a Qt parent. `QAbstractItemView.setModel()` does not automatically delete the old data model or selection model. A component with exclusive ownership must close its old resources and arrange deletion after detaching them; shared objects must not be deleted prematurely. Tests should process DeferredDelete and inspect object counts across repeated operations. See [Qt model ownership](https://doc.qt.io/qt-6/qabstractitemview.html#setModel).

### Display Holder / 显示持有方
A QLabel, QGraphicsPixmapItem, movie or cache can retain pixels independently of the caller's source field. Clearing `_pixmap` does not clear a label's displayed pixmap. Count pixel buffers with sharing in mind: a 1:1 implicit-shared pixmap is not necessarily another full buffer, whereas a differently scaled raster may add storage proportional to the square of its linear zoom.

### Hidden, CloseAccepted and Destroyed / 窗口状态
A hidden or accepted-close window may remain a QObject child of its owner. Removing it from a tracking list does not remove parent ownership or display bindings. Retire heavy resources at the defined accepted-close boundary; destroying the window is a separate lifecycle decision. A rejected close must preserve usable content.

### Wrapper Liveness / 包装对象有效性
A non-None Python wrapper may outlive its C++ object. `QGraphicsScene.clear()` deletes its items; related Python fields and state predicates must be reset consistently. Use `shiboken6.isValid()` in focused diagnostics, not as a substitute for sound ownership and state transitions throughout application code.

### Resource Retirement / 资源退役
`Active → Detached → ProducerClosed → DeleteScheduled → Destroyed` separates consumer detachment, producer shutdown and actual destruction. Closing an iterator does not necessarily clear buffered rows; scheduling deletion does not prove it has run. Reload resource teardown is distinct from resetting user filters, navigation or zoom. See [ADR-002](adr/ADR-002_preview_resource_retirement.md).

### Model Notification Transaction / 模型通知事务
Prepare a limited batch without changing public dimensions, call beginInsertRows/beginInsertColumns before publishing structural changes, and finish with the matching end operation. aboutTo observers must still see the old structure. Post-operation rowCount assertions alone do not validate this contract.

### Artifact Identity / 构建产物身份
Performance comparisons require a baseline artifact and a candidate artifact built with the same controlled toolchain/settings. Record executable hash, source commit plus any uncommitted patch identity, Qt/Python/Nuitka versions, architecture, entitlements, workload and configuration. A shared version string or HEAD alone cannot identify an uncommitted candidate.

### Bounded FIFO vs LRU / 有界缓存策略
Entry bounds and eviction policy are separate contracts. NavigationHistory's current dictionaries evict the oldest insertion; overwriting a path does not promote it to most-recently-used. The first optimization batch preserves that existing policy. Do not silently describe or change it as LRU merely because other image caches use LRU.
