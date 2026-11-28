import os
import shutil
import builtins
import traceback

from datetime import datetime
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO


# ============================================================
# DNSC E-CLEARANCE HUB AUTOMATION
# ============================================================

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

DROP_FOLDER = os.path.join(PROJECT_DIR, "drop_folder")
ARCHIVE_FOLDER = os.path.join(PROJECT_DIR, "archive")
LOG_FOLDER = os.path.join(PROJECT_DIR, "logs")

os.makedirs(DROP_FOLDER, exist_ok=True)
os.makedirs(ARCHIVE_FOLDER, exist_ok=True)
os.makedirs(LOG_FOLDER, exist_ok=True)

RUN_TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")

LOG_FILE = os.path.join(
    LOG_FOLDER,
    f"automation_{RUN_TIMESTAMP}.log"
)


# ============================================================
# LOGGING
# ============================================================

def write_log(message):

    timestamp = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    line = f"[{timestamp}] {message}"

    print(line)

    with open(
        LOG_FILE,
        "a",
        encoding="utf-8"
    ) as file:

        file.write(line + "\n")


# ============================================================
# CAPTURE IMPORTER OUTPUT
# ============================================================

def run_importer(name, function, success_markers):

    write_log("=" * 60)
    write_log(f"STARTING: {name}")

    output_buffer = StringIO()
    original_input = builtins.input

    try:

        # Automatically confirm the import.
        builtins.input = lambda prompt="": "IMPORT"

        with redirect_stdout(output_buffer):
            with redirect_stderr(output_buffer):
                function()

        output = output_buffer.getvalue()

        # Save importer output to the automation log.
        if output:
            with open(LOG_FILE, "a", encoding="utf-8") as file:
                file.write(output)

                if not output.endswith("\n"):
                    file.write("\n")

            print(output)

        # Check for successful import.
        if any(marker in output for marker in success_markers):

            write_log(f"SUCCESS: {name}")
            return True

        write_log(
            f"FAILED: {name} - "
            "No success confirmation was detected."
        )

        return False

    except Exception as error:

        output = output_buffer.getvalue()

        # Check whether the importer rejected a previously
        # imported file. This is a safe skip, not a failure.
        if "already been imported" in str(error).lower():

            if output:
                with open(LOG_FILE, "a", encoding="utf-8") as file:
                    file.write(output)

                    if not output.endswith("\n"):
                        file.write("\n")

                print(output)

            write_log(
                f"SKIPPED: {name} - "
                "File was already imported previously."
            )

            return True

        # Log other errors normally.
        if output:
            with open(LOG_FILE, "a", encoding="utf-8") as file:
                file.write(output)

        write_log(f"ERROR: {name}")
        write_log(str(error))

        with open(LOG_FILE, "a", encoding="utf-8") as file:
            file.write(traceback.format_exc())

        return False

    finally:

        builtins.input = original_input


# ============================================================
# ARCHIVE PROCESSED FILES
# ============================================================

def archive_files(files, source_name):

    archive_run_folder = os.path.join(
        ARCHIVE_FOLDER,
        RUN_TIMESTAMP
    )

    os.makedirs(
        archive_run_folder,
        exist_ok=True
    )

    archived_count = 0

    for file_path in files:

        if not os.path.exists(file_path):
            continue

        filename = os.path.basename(file_path)

        destination = os.path.join(
            archive_run_folder,
            filename
        )

        shutil.move(
            file_path,
            destination
        )

        write_log(
            f"ARCHIVED: {filename}"
        )

        archived_count += 1

    write_log(
        f"{source_name}: "
        f"{archived_count} file(s) archived."
    )


# ============================================================
# REGISTRAR SYNCHRONIZATION
# ============================================================

def run_registrar_sync():

    import registrar_sync

    return run_importer(
        "Registrar Synchronization",
        registrar_sync.main,
        [
            "IMPORT COMPLETED",
            "No new students to import."
        ]
    )


# ============================================================
# LIBRARY IMPORT
# ============================================================

def run_library_import():

    import library_importer

    # Check whether a new source file exists
    if not os.path.exists(library_importer.LIBRARY_FILE):

        write_log(
            "SKIPPED: Library Import - "
            "No new source file found in drop folder."
        )

        return True

    success = run_importer(
        "Library Import",
        library_importer.run_import,
        [
            "LIBRARY IMPORT SUCCESSFUL"
        ]
    )

    if success:

        archive_files(
            [
                library_importer.LIBRARY_FILE,
                library_importer.MANIFEST_FILE
            ],
            "Library"
        )

    return success


# ============================================================
# ACCOUNTING IMPORT
# ============================================================

def run_accounting_import():

    import accounting_importer

    # Check whether a new source file exists
    if not os.path.exists(
        accounting_importer.ACCOUNTING_FILE
    ):

        write_log(
            "SKIPPED: Accounting Import - "
            "No new source file found in drop folder."
        )

        return True

    success = run_importer(
        "Accounting Import",
        accounting_importer.run_import,
        [
            "ACCOUNTING IMPORT SUCCESSFUL",
            "IMPORT COMPLETED"
        ]
    )

    if success:

        archive_files(
            [
                accounting_importer.ACCOUNTING_FILE,
                accounting_importer.MANIFEST_FILE
            ],
            "Accounting"
        )

    return success

# ============================================================
# MAIN AUTOMATION
# ============================================================

def main():

    write_log("=" * 60)
    write_log("DNSC E-CLEARANCE HUB AUTOMATION STARTED")

    write_log(
        f"Project directory: {PROJECT_DIR}"
    )

    write_log(
        f"Drop folder: {DROP_FOLDER}"
    )

    results = {}

    # 1. Registrar synchronization
    results["Registrar"] = run_registrar_sync()

    # 2. Library import
    results["Library"] = run_library_import()

    # 3. Accounting import
    results["Accounting"] = run_accounting_import()

    # 4. Daily HOLD report
    write_log("=" * 60)
    write_log("STARTING: Daily HOLD Report")

    try:

        import hold_report

        report_file = hold_report.generate_report()

        if report_file and os.path.exists(report_file):

            write_log(
                f"SUCCESS: Daily HOLD Report"
            )

            write_log(
                f"REPORT GENERATED: {report_file}"
            )

            results["Daily HOLD Report"] = True

        else:

            write_log(
                "FAILED: Daily HOLD Report - "
                "Report file was not created."
            )

            results["Daily HOLD Report"] = False

    except Exception as error:

        write_log(
            f"ERROR: Daily HOLD Report - {error}"
        )

        with open(
            LOG_FILE,
            "a",
            encoding="utf-8"
        ) as file:

            file.write(traceback.format_exc())

        results["Daily HOLD Report"] = False

    # ========================================================
    # AUTOMATION SUMMARY
    # ========================================================

    write_log("=" * 60)
    write_log("AUTOMATION SUMMARY")

    for task, success in results.items():

        status = (
            "SUCCESS"
            if success
            else "FAILED"
        )

        write_log(
            f"{task}: {status}"
        )

    successful_tasks = sum(
        results.values()
    )

    total_tasks = len(results)

    write_log(
        f"Completed: {successful_tasks}/{total_tasks}"
    )

    write_log(
        f"Log file: {LOG_FILE}"
    )

    if successful_tasks == total_tasks:

        write_log(
            "AUTOMATION FINISHED SUCCESSFULLY"
        )

    else:

        write_log(
            "AUTOMATION FINISHED WITH ERRORS"
        )


# ============================================================
# EXECUTION
# ============================================================

if __name__ == "__main__":

    main()