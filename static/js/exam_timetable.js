function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[ch]));
}

let selectedId = "";

// ===============================
// Page Load
// ===============================

window.onload = function () {

    loadCurrentShift();
    loadSemester();
    loadSubjects();
    loadFaculty();
    loadRooms();
    loadExam();

    document.getElementById("department").addEventListener("change", function () {

        loadSemester();
        loadSubjects();

    });

    document.getElementById("semester").addEventListener("change", function () {

        loadSubjects();

    });

    document.getElementById("search").addEventListener("keyup", searchExam);

};

// ===============================
// Current Shift
// ===============================


function loadCurrentShift() {

    fetch("/get_admin_shift")

        .then(res => res.json())

        .then(data => {

            if (data.success) {

                document.getElementById("currentShift").innerText =
                    data.shift;

            }

            else {

                window.location.href = "/select_shift";

            }

        })

        .catch(error => {

            console.log("Shift Error:", error);

        });

}

// ===============================
// Semester
// ===============================

function loadSemester() {

    let dept = document.getElementById("department").value;

    let semester = document.getElementById("semester");

    semester.innerHTML = "";

    if (dept == "BCA1") {

        semester.innerHTML += `
            <option value="1">Semester 1</option>
            <option value="2">Semester 2</option>
        `;

    }

    else if (dept == "BCA2") {

        semester.innerHTML += `
            <option value="3">Semester 3</option>
            <option value="4">Semester 4</option>
        `;

    }

    else if (dept == "BCA3") {

        semester.innerHTML += `
            <option value="5">Semester 5</option>
            <option value="6">Semester 6</option>
        `;

    }

    else if (dept == "MCA1") {

        semester.innerHTML += `
            <option value="1">Semester 1</option>
            <option value="2">Semester 2</option>
        `;

    }

    else if (dept == "MCA2") {

        semester.innerHTML += `
            <option value="3">Semester 3</option>
            <option value="4">Semester 4</option>
        `;

    }

}

// ===============================
// Subject
// ===============================

function loadSubjects() {

    let department =
        document.getElementById("department").value;

    let semester =
        document.getElementById("semester").value;

    let subject =
        document.getElementById("subject");

    // Clear subject dropdown
    subject.innerHTML =
        "<option value=''>Select Subject</option>";

    // Department or semester not selected
    if (department === "" || semester === "") {
        return;
    }

    return fetch(
        "/get_exam_subjects?department=" +
        encodeURIComponent(department) +
        "&semester=" +
        encodeURIComponent(semester)
    )

        .then(response => response.json())

        .then(data => {

            console.log("Exam Subjects:", data);

            data.forEach(function (s) {

                subject.innerHTML += `
                <option value="${s.subject_id}">
                    ${escapeHtml(s.subject_code)} - ${escapeHtml(s.subject_name)}
                </option>
            `;

            });

        })

        .catch(error => {

            console.log(
                "Exam Subject Loading Error:",
                error
            );

        });

}

// ===============================
// Faculty
// ===============================

function loadFaculty() {

    fetch("/get_teaching_faculty")
        .then(res => res.json())
        .then(data => {

            let faculty = document.getElementById("faculty");

            faculty.innerHTML = "<option value=''>Select Invigilator</option>";

            data.forEach(f => {

                faculty.innerHTML += `
            <option value="${f.faculty_id}">
                ${escapeHtml(f.faculty_name)}
            </option>
            `;

            });

        });

}

// ===============================
// Room
// ===============================

function loadRooms() {

    fetch("/get_room")
        .then(res => res.json())
        .then(data => {

            let room = document.getElementById("room");

            room.innerHTML = "<option value=''>Select Room</option>";

            data.forEach(r => {

                room.innerHTML += `
            <option value="${r.room_id}">
                ${escapeHtml(r.room_number)}
            </option>
            `;

            });

        });

}

// ===============================
// Load Exam
// ===============================

function loadExam() {
    fetch("/get_exam")
        .then(res => res.json())
        .then(data => {
            const table = data.map(e => {
                const date = new Date(e.exam_date);
                const displayDate = Number.isNaN(date.getTime()) ? "" :
                    String(date.getDate()).padStart(2, "0") + "/" +
                    String(date.getMonth() + 1).padStart(2, "0") + "/" + date.getFullYear();
                const displayStart = e.start_time ? String(e.start_time).substring(0, 5) : "";
                const displayEnd = e.end_time ? String(e.end_time).substring(0, 5) : "";
                return `
                    <tr data-record="${encodeURIComponent(JSON.stringify(e))}" style="cursor:pointer">
                        <td>${escapeHtml(e.academic_year)}</td>
                        <td>${escapeHtml(e.exam_name)}</td>
                        <td>${escapeHtml(e.department)}</td>
                        <td>${escapeHtml(e.semester)}</td>
                        <td>${escapeHtml(e.shift)}</td>
                        <td>${escapeHtml(e.subject_name)}</td>
                        <td>${escapeHtml(displayDate)}</td>
                        <td>${escapeHtml(e.session)}</td>
                        <td>${escapeHtml(displayStart)} - ${escapeHtml(displayEnd)}</td>
                        <td>${escapeHtml(e.room_number)}</td>
                        <td>${escapeHtml(e.faculty_name)}</td>
                    </tr>`;
            }).join("");
            const target = document.getElementById("examTable");
            target.innerHTML = table;
            target.querySelectorAll("tr[data-record]").forEach(row => row.addEventListener("click", () => {
                const e = JSON.parse(decodeURIComponent(row.dataset.record));
                selectExam(e.exam_id, e.academic_year, e.exam_name, e.department, e.semester,
                    e.shift, e.subject_id, e.exam_date, e.session, e.start_time, e.end_time,
                    e.room_id, e.faculty_id);
            }));
        })
        .catch(error => console.error("Exam loading error:", error));
}

// ===============================
// Save
// ===============================

function saveExam() {

    fetch("/add_exam", {

        method: "POST",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            academic_year: document.getElementById("academic_year").value,
            exam_name: document.getElementById("exam_name").value,
            department: document.getElementById("department").value,
            semester: document.getElementById("semester").value,
            subject_id: document.getElementById("subject").value,
            exam_date: document.getElementById("exam_date").value,
            session: document.getElementById("session").value,
            start_time: document.getElementById("start_time").value,
            end_time: document.getElementById("end_time").value,
            room_id: document.getElementById("room").value,
            faculty_id: document.getElementById("faculty").value

        })

    })

        .then(res => res.json())

        .then(data => {

            alert(data.message);

            loadExam();

            clearForm();

        });

}


// ===============================
// Select Exam
// ===============================

async function selectExam(
    id,
    academicYear,
    name,
    dept,
    sem,
    shift,
    subject,
    date,
    session,
    start,
    end,
    room,
    faculty
) {

    selectedId = id;

    document.getElementById("academic_year").value =
        academicYear;

    document.getElementById("exam_id").value =
        id;

    document.getElementById("exam_name").value =
        name;

    document.getElementById("department").value =
        dept;

    // Load semester options
    loadSemester();

    // Select semester
    document.getElementById("semester").value =
        sem;

    // Load subjects and wait until they finish
    await loadSubjects();

    // Set subject
    document.getElementById("subject").value =
        subject;

    // Date
    document.getElementById("exam_date").value =
        date || "";

    // Session
    document.getElementById("session").value =
        session || "";

    // Start time
    document.getElementById("start_time").value =
        start ? start.substring(0, 5) : "";

    // End time
    document.getElementById("end_time").value =
        end ? end.substring(0, 5) : "";

    // Room
    document.getElementById("room").value =
        room || "";

    // Invigilator
    document.getElementById("faculty").value =
        faculty || "";

}


// ===============================
// Update Exam
// ===============================

function updateExam() {

    if (selectedId == "") {

        alert("Select an Exam");

        return;

    }

    fetch("/update_exam/" + selectedId, {

        method: "PUT",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            academic_year: document.getElementById("academic_year").value,

            exam_name: document.getElementById("exam_name").value,

            department: document.getElementById("department").value,

            semester: document.getElementById("semester").value,

            subject_id: document.getElementById("subject").value,

            exam_date: document.getElementById("exam_date").value,

            session: document.getElementById("session").value,

            start_time: document.getElementById("start_time").value,

            end_time: document.getElementById("end_time").value,

            room_id: document.getElementById("room").value,

            faculty_id: document.getElementById("faculty").value

        })

    })

        .then(response => response.json())

        .then(data => {

            alert(data.message);

            loadExam();

            clearForm();

        })

        .catch(error => {

            console.log(error);

        });

}


// ===============================
// Delete
// ===============================

// function deleteExam() {

//     if (selectedId == "") {

//         alert("Select an Exam");

//         return;

//     }

//     fetch("/delete_exam/" + selectedId, {

//         method: "DELETE"

//     })

//         .then(res => res.json())

//         .then(data => {

//             alert(data.message);

//             loadExam();

//             clearForm();

//         });

// }


//===============================
// Delete Examination
//===============================

async function deleteExam() {

    const id = String(selectedId ?? "").trim();

    if (!/^\d+$/.test(id)) {
        alert("Please select a valid examination.");
        return;
    }

    const confirmed = window.confirm(
        `Are you sure you want to delete examination ID ${id}?`
    );

    if (!confirmed) {
        return;
    }

    try {

        const response = await fetch(
            "/delete_exam/" + encodeURIComponent(id),
            {
                method: "DELETE",
                headers: {
                    "Accept": "application/json"
                }
            }
        );

        const responseText = await response.text();

        let data;

        try {
            data = JSON.parse(responseText);
        } catch {
            alert(
                `Unexpected server response (HTTP ${response.status}). ` +
                "Please check your login session and server response."
            );
            console.error("Delete Exam Response:", responseText);
            return;
        }

        if (!response.ok) {
            alert(data.message || "Unable to delete examination.");
            return;
        }

        alert(data.message || "Exam Deleted Successfully");

        await loadExam();
        clearForm();

    } catch (error) {

        console.error("Delete Exam Error:", error);

        alert(
            "Network error. Examination deletion could not be confirmed."
        );

    }
}


// ===============================
// Clear
// ===============================

function clearForm() {

    selectedId = "";

    document.getElementById("exam_id").value = "";

    document.getElementById("exam_name").selectedIndex = 0;

    document.getElementById("department").selectedIndex = 0;

    loadSemester();

    loadSubjects();

    document.getElementById("exam_date").value = "";

    document.getElementById("session").selectedIndex = 0;

    document.getElementById("start_time").value = "";

    document.getElementById("end_time").value = "";

    document.getElementById("room").selectedIndex = 0;

    document.getElementById("faculty").selectedIndex = 0;

}
// ===============================
// Search
// ===============================

function searchExam() {

    let value = document.getElementById("search").value.toLowerCase();

    let rows = document.querySelectorAll("#examTable tr");

    rows.forEach(function (row) {

        row.style.display = row.innerText.toLowerCase().includes(value)
            ? ""
            : "none";

    });

}