window.onload = function () {

    fetch("/dashboard_count")

        .then(res => res.json())

        .then(data => {

            document.getElementById("faculty_count").innerHTML = data.faculty;

            document.getElementById("subject_count").innerHTML = data.subject;

            document.getElementById("room_count").innerHTML = data.room;

            document.getElementById("student_count").innerHTML = data.student;

            document.getElementById("timetable_count").innerHTML = data.timetable;

            document.getElementById("exam_count").innerHTML = data.exam;

        });

}
